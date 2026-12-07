"""National Bureau of Statistics of China (NBS) data portal provider.

Portal: https://data.stats.gov.cn/dg/website/page.html (reverse-engineered JSON API).

Series code: "<catalog_id>/<indicator_id>". One POST per catalog. Browse codes with
    python -m statapp.providers.nbs tree [pid] [--freq A|M|Q]
    python -m statapp.providers.nbs indicators <catalog_id>

Period codes in responses: annual "2025YY", monthly "202510MM", quarterly "202503SS"
(quarter n -> "0n"). The same shapes (joined by "-") are used for the `dts` range.
Note: many monthly/quarterly catalogs are split by era (e.g. CPI "(2021-2025)"),
so a series only has data inside the era of the catalog it points at.

Values are returned in the source unit; scale via SeriesDef.scale.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

import httpx
import pandas as pd

from statapp.models import OBS_COLUMNS, Frequency
from statapp.providers.base import Provider, ProviderError, register_provider
from statapp.providers.http import make_client, post_json

BASE_URL = "https://data.stats.gov.cn/dg/website/publicrelease/web/external/"
REFERER = "https://data.stats.gov.cn/dg/website/page.html"
HEADERS = {"Referer": REFERER, "Content-Type": "application/json;charset=UTF-8"}

# Tree roots per frequency: (queryIndexTreeAsync `code`, root _id).
TREES: dict[str, tuple[int, str]] = {
    "M": (1, "fc982599aa684be7969d7b90b1bd0e84"),  # 月度数据
    "Q": (2, "a94b8b7365a94874968cabbe392cf679"),  # 季度数据
    "A": (3, "884c062607104a91967b22742537f44f"),  # 年度数据
}
# Other roots seen: code 4 分省月度, 5 分省季度, 6 分省年度, 7 主要城市月度价格.

DEFAULT_REGION = "000000000000"
DEFAULT_REGION_NAME = "全国"
DEFAULT_START = {"A": 1949, "Q": 1992, "M": 1990}

_PERIOD_RE: dict[str, tuple[re.Pattern[str], str]] = {
    "A": (re.compile(r"^(\d{4})YY$"), "{0}"),
    "Q": (re.compile(r"^(\d{4})0([1-4])SS$"), "{0}-Q{1}"),
    "M": (re.compile(r"^(\d{4})(0[1-9]|1[0-2])MM$"), "{0}-{1}"),
}
_CANON_RE: dict[str, re.Pattern[str]] = {
    "A": re.compile(r"^(\d{4})$"),
    "Q": re.compile(r"^(\d{4})-Q([1-4])$"),
    "M": re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$"),
}


def _today() -> dt.date:
    return dt.date.today()


def _to_dt(canonical: str, frequency: str) -> str:
    """Canonical period -> NBS dts token."""
    m = _CANON_RE[frequency].match(canonical)
    if not m:
        raise ProviderError(f"nbs: '{canonical}' is not a valid {frequency} period")
    y, n = m.group(1), m.group(2) if frequency != "A" else None
    return {"A": f"{y}YY", "Q": f"{y}0{n}SS", "M": f"{y}{n}MM"}[frequency]


def _start_period(start: Any, frequency: str) -> str:
    s = str(start)
    if re.fullmatch(r"\d{4}", s):
        return {"A": s, "Q": f"{s}-Q1", "M": f"{s}-01"}[frequency]
    return s


def _now_period(frequency: str) -> str:
    t = _today()
    return {"A": f"{t.year}", "Q": f"{t.year}-Q{(t.month - 1) // 3 + 1}", "M": f"{t.year}-{t.month:02d}"}[frequency]


@register_provider
class NbsProvider(Provider):
    name = "nbs"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or make_client(timeout=60.0)

    def fetch(
        self,
        codes: Mapping[str, str],
        frequency: Frequency,
        params: Mapping[str, Any],
        since: str | None = None,
    ) -> pd.DataFrame:
        if frequency not in _PERIOD_RE:
            raise ProviderError(f"nbs: unsupported frequency '{frequency}'")
        region = str(params.get("region", DEFAULT_REGION))
        region_name = str(params.get("region_name", DEFAULT_REGION_NAME))
        root_id = str(params.get("root_id") or TREES[frequency][1])
        start = _start_period(params.get("start", DEFAULT_START[frequency]), frequency)
        first = max(since, start) if since else start
        end = _now_period(frequency)
        if first > end:
            return pd.DataFrame(columns=OBS_COLUMNS).astype({"value": float})
        dts = f"{_to_dt(first, frequency)}-{_to_dt(end, frequency)}"

        # catalog -> indicator -> [series ids]
        groups: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        for series_id, code in codes.items():
            cid, sep, iid = str(code).partition("/")
            if not sep or not cid.strip() or not iid.strip() or "/" in iid:
                raise ProviderError(f"nbs: series '{series_id}': code '{code}' must be '<catalog_id>/<indicator_id>'")
            groups[cid.strip()][iid.strip()].append(series_id)

        records: list[tuple[str, str, float]] = []
        for cid, indicators in groups.items():
            body = {
                "cid": cid,
                "indicatorIds": list(indicators),
                "daCatalogId": "",
                "das": [{"text": region_name, "value": region}],
                "showType": "1",
                "dts": [dts],
                "rootId": root_id,
            }
            payload = post_json(self._client, BASE_URL + "stream/esData", body, HEADERS)
            records.extend(self._parse(payload, indicators, frequency, region, first, cid))

        df = pd.DataFrame(records, columns=OBS_COLUMNS)
        df["value"] = df["value"].astype(float)
        return df.sort_values(["series_id", "period"], ignore_index=True)

    @staticmethod
    def _parse(
        payload: Any,
        indicators: Mapping[str, list[str]],
        frequency: str,
        region: str,
        since: str,
        cid: str,
    ) -> list[tuple[str, str, float]]:
        if not isinstance(payload, dict):
            raise ProviderError(f"nbs: unexpected response for catalog {cid}: {str(payload)[:200]}")
        if payload.get("success") is False:
            raise ProviderError(f"nbs error for catalog {cid}: {payload.get('message') or str(payload)[:200]}")
        data = payload.get("data")
        if not isinstance(data, list):
            raise ProviderError(f"nbs: unexpected response shape for catalog {cid}: {str(payload)[:200]}")
        pattern, template = _PERIOD_RE[frequency]
        out: list[tuple[str, str, float]] = []
        for entry in data:
            if not isinstance(entry, dict) or not isinstance(entry.get("values"), list):
                raise ProviderError(f"nbs: unexpected data entry for catalog {cid}: {str(entry)[:200]}")
            raw = str(entry.get("code"))
            m = pattern.match(raw)
            if not m:
                raise ProviderError(f"nbs: period code '{raw}' does not match frequency {frequency}")
            period = template.format(*m.groups())
            if period < since:
                continue
            for v in entry["values"]:
                sids = indicators.get(str(v.get("_id")))
                if not sids or v.get("da", region) != region:
                    continue
                try:
                    value = float(str(v.get("value", "")).strip())
                except ValueError:
                    continue
                if value != value:  # NaN
                    continue
                out.extend((sid, period, value) for sid in sids)
        return out
