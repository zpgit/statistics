"""Eastmoney data-center provider (datacenter-web.eastmoney.com).

One "report" (e.g. RPT_ECONOMY_CPI) is a table with a date column and many
value columns; series codes are column names. The API supports server-side
column selection (`columns=`) and filtering (`filter=(COL>='YYYY-MM-DD')`).
Errors come back as HTTP 200 with `success: false`; code 9201 means "no data".
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx
import pandas as pd

from statapp.models import OBS_COLUMNS, Frequency
from statapp.providers.base import Provider, ProviderError, register_provider
from statapp.providers.http import get_json, make_client

URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
_EMPTY_CODE = 9201


def _period(date: str, frequency: str) -> str:
    year, month = date[:4], int(date[5:7])
    if frequency == "M":
        return f"{year}-{month:02d}"
    if frequency == "Q":
        return f"{year}-Q{(month - 1) // 3 + 1}"
    return year


def _since_date(since: str) -> str:
    """Canonical period -> first day of that period as YYYY-MM-DD."""
    if "-Q" in since:
        year, q = since.split("-Q")
        return f"{year}-{(int(q) - 1) * 3 + 1:02d}-01"
    if len(since) == 4:
        return f"{since}-01-01"
    return f"{since}-01"


def _number(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


@register_provider
class EastmoneyProvider(Provider):
    name = "eastmoney"

    def __init__(self, client: httpx.Client | None = None, page_size: int = 500) -> None:
        self._client = client or make_client()
        self._page_size = page_size

    def _page(self, query: dict[str, Any], page: int) -> dict[str, Any] | None:
        payload = get_json(self._client, URL, {**query, "pageNumber": page})
        if not isinstance(payload, dict):
            raise ProviderError(f"eastmoney: unexpected response: {str(payload)[:200]}")
        if not payload.get("success"):
            if payload.get("code") == _EMPTY_CODE:
                return None
            raise ProviderError(
                f"eastmoney: request failed (code {payload.get('code')}): {payload.get('message')}"
            )
        result = payload.get("result")
        if not isinstance(result, dict) or not isinstance(result.get("data"), list):
            raise ProviderError("eastmoney: response has no result.data")
        return result

    def fetch(
        self,
        codes: Mapping[str, str],
        frequency: Frequency,
        params: Mapping[str, Any],
        since: str | None = None,
    ) -> pd.DataFrame:
        report = params.get("report")
        if not report:
            raise ProviderError("eastmoney: params.report is required")
        date_col = params.get("date_column", "REPORT_DATE")
        query: dict[str, Any] = {
            "reportName": report,
            "columns": ",".join([date_col, *dict.fromkeys(codes.values())]),
            "sortColumns": date_col,
            "sortTypes": -1,
            "pageSize": self._page_size,
        }
        if since:
            query["filter"] = f"({date_col}>='{_since_date(since)}')"

        rows: list[dict[str, Any]] = []
        page, pages = 1, 1
        while page <= pages:
            result = self._page(query, page)
            if result is None:
                break
            pages = int(result.get("pages") or 1)
            rows.extend(result["data"])
            page += 1

        if rows:
            present = set().union(*(r.keys() for r in rows))
            for code in codes.values():
                if code not in present:
                    raise ProviderError(f"eastmoney: column '{code}' not found in report {report}")

        out: dict[tuple[str, str], float] = {}
        for row in rows:
            date = row.get(date_col)
            if not isinstance(date, str) or len(date) < 7:
                continue
            period = _period(date, frequency)
            if since and period < since:
                continue
            for sid, code in codes.items():
                value = _number(row.get(code))
                if value is not None:
                    out.setdefault((sid, period), value)
        df = pd.DataFrame([(s, p, v) for (s, p), v in out.items()], columns=OBS_COLUMNS)
        return df.sort_values(["series_id", "period"], ignore_index=True)
