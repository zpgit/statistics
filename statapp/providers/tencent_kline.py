"""Tencent Finance K-line provider (web.ifzq.gtimg.cn): index/stock price bars.

One request returns up to `_COUNT` monthly bars for one symbol (`symbol`, e.g.
"sh000001" = SSE Composite). Series codes are bar field names (see _FIELDS).
Rows are `[date, open, close, high, low, volume, ...]`; a bar's date is the last
trading day of the bar and the newest bar is the in-progress month. Only monthly
data is supported (the API has no quarterly bars and its yearly bars are
incomplete). An unknown symbol gives HTTP 200 with an empty bar list.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx
import pandas as pd

from statapp.models import OBS_COLUMNS, Frequency
from statapp.providers.base import Provider, ProviderError, register_provider
from statapp.providers.http import get_json, make_client

URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"

# Field name -> position in a bar row.
_FIELDS = {"open": 1, "close": 2, "high": 3, "low": 4, "volume": 5}
_ADJUST = {"", "qfq", "hfq"}
_COUNT = 1000


def _period(date: str) -> str:
    return f"{date[:4]}-{int(date[5:7]):02d}"


def _start(since: str) -> str:
    """Canonical monthly period (YYYY-MM) -> first day of that month."""
    return f"{since[:4]}-{since[5:7]}-01"


def _number(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


@register_provider
class TencentKlineProvider(Provider):
    name = "tencent_kline"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or make_client()

    def fetch(
        self,
        codes: Mapping[str, str],
        frequency: Frequency,
        params: Mapping[str, Any],
        since: str | None = None,
    ) -> pd.DataFrame:
        if frequency != "M":
            raise ProviderError(f"tencent_kline: only monthly data is supported, not '{frequency}'")
        symbol = params.get("symbol")
        if not symbol:
            raise ProviderError("tencent_kline: params.symbol is required")
        adjust = params.get("adjust") or ""
        if adjust not in _ADJUST:
            raise ProviderError(f"tencent_kline: adjust must be one of {sorted(_ADJUST)}, got '{adjust}'")
        for code in codes.values():
            if code not in _FIELDS:
                raise ProviderError(
                    f"tencent_kline: unknown field '{code}'; available: {sorted(_FIELDS)}"
                )
        # params.start (YYYY-MM) drops bars before it, e.g. where a source's early history is unreliable.
        first = params.get("start")
        if first and (not since or str(first) > since):
            since = str(first)
        start = _start(since) if since else ""
        query = {"param": f"{symbol},month,{start},,{_COUNT},{adjust}"}
        payload = get_json(self._client, URL, query)
        if not isinstance(payload, dict) or payload.get("code") != 0:
            msg = payload.get("msg") if isinstance(payload, dict) else None
            raise ProviderError(f"tencent_kline: request for '{symbol}' rejected ({msg})")
        data = payload.get("data")
        entry = data.get(symbol) if isinstance(data, dict) else None
        if not isinstance(entry, dict):
            raise ProviderError(f"tencent_kline: no data for symbol '{symbol}'")
        rows = entry.get(f"{adjust}month")  # adjusted requests use qfqmonth / hfqmonth
        if not isinstance(rows, list) or not rows:
            raise ProviderError(f"tencent_kline: no bars for symbol '{symbol}'")

        out: dict[tuple[str, str], float] = {}
        for row in rows:  # chronological; later bars overwrite earlier ones for a period
            if not isinstance(row, list) or not row:
                continue
            date = str(row[0])
            if len(date) < 7 or not date[:4].isdigit() or not date[5:7].isdigit():
                continue
            period = _period(date)
            if since and period < since:
                continue
            for sid, code in codes.items():
                idx = _FIELDS[code]
                value = _number(row[idx]) if idx < len(row) else None
                if value is not None:
                    out[(sid, period)] = value
        df = pd.DataFrame([(s, p, v) for (s, p), v in out.items()], columns=OBS_COLUMNS)
        return df.sort_values(["series_id", "period"], ignore_index=True)
