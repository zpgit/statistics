"""Eastmoney K-line provider (push2his.eastmoney.com): index/stock price bars.

One request returns bars for one security (`secid`, e.g. "1.000001" = SSE
Composite) at monthly/quarterly/yearly resolution. Series codes are bar field
names (see _FIELDS). A bar's date is the last trading day of the bar; the
newest bar is the in-progress period. An invalid secid gives HTTP 200 with
`data: null`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx
import pandas as pd

from statapp.models import OBS_COLUMNS, Frequency
from statapp.providers.base import Provider, ProviderError, register_provider
from statapp.providers.http import get_json, make_client

URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"

# Field name -> position in the kline CSV (f51..f61).
_FIELDS = {
    "open": 1, "close": 2, "high": 3, "low": 4, "volume": 5, "amount": 6,
    "amplitude": 7, "change_pct": 8, "change": 9, "turnover": 10,
}
_KLT = {"M": 103, "Q": 104, "A": 106}


def _period(date: str, frequency: str) -> str:
    year, month = date[:4], int(date[5:7])
    if frequency == "M":
        return f"{year}-{month:02d}"
    if frequency == "Q":
        return f"{year}-Q{(month - 1) // 3 + 1}"
    return year


def _beg(since: str) -> str:
    """Canonical period -> first day of that period as YYYYMMDD."""
    if "-Q" in since:
        year, q = since.split("-Q")
        return f"{year}{(int(q) - 1) * 3 + 1:02d}01"
    if len(since) == 4:
        return f"{since}0101"
    return f"{since[:4]}{since[5:7]}01"


def _number(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


@register_provider
class EastmoneyKlineProvider(Provider):
    name = "eastmoney_kline"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or make_client()

    def fetch(
        self,
        codes: Mapping[str, str],
        frequency: Frequency,
        params: Mapping[str, Any],
        since: str | None = None,
    ) -> pd.DataFrame:
        secid = params.get("secid")
        if not secid:
            raise ProviderError("eastmoney_kline: params.secid is required")
        for code in codes.values():
            if code not in _FIELDS:
                raise ProviderError(
                    f"eastmoney_kline: unknown field '{code}'; available: {sorted(_FIELDS)}"
                )
        query = {
            "secid": secid,
            "fields1": "f1,f2,f3",
            "fields2": ",".join(f"f{51 + i}" for i in range(11)),
            "klt": _KLT[frequency],
            "fqt": params.get("adjust", 0),
            "beg": _beg(since) if since else 0,
            "end": "20500101",
        }
        payload = get_json(self._client, URL, query)
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            rc = payload.get("rc") if isinstance(payload, dict) else None
            raise ProviderError(f"eastmoney_kline: no data for secid '{secid}' (rc={rc})")
        klines = data.get("klines")
        if not isinstance(klines, list):
            raise ProviderError(f"eastmoney_kline: response for '{secid}' has no klines")

        out: dict[tuple[str, str], float] = {}
        for line in klines:  # chronological; later bars overwrite earlier ones for a period
            parts = str(line).split(",")
            date = parts[0]
            if len(date) < 7 or not date[:4].isdigit() or not date[5:7].isdigit():
                continue
            period = _period(date, frequency)
            if since and period < since:
                continue
            for sid, code in codes.items():
                idx = _FIELDS[code]
                value = _number(parts[idx]) if idx < len(parts) else None
                if value is not None:
                    out[(sid, period)] = value
        df = pd.DataFrame([(s, p, v) for (s, p), v in out.items()], columns=OBS_COLUMNS)
        return df.sort_values(["series_id", "period"], ignore_index=True)
