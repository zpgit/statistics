"""World Bank indicators API (v2) provider."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import httpx
import pandas as pd

from statapp.models import OBS_COLUMNS, Frequency
from statapp.providers.base import Provider, ProviderError, register_provider
from statapp.providers.http import get_json, make_client

BASE_URL = "https://api.worldbank.org/v2/country/{country}/indicator/{code}"

# frequency -> (regex on the API's date string, canonical period template)
_DATE_FORMATS: dict[str, tuple[re.Pattern[str], str]] = {
    "A": (re.compile(r"^(\d{4})$"), "{0}"),
    "Q": (re.compile(r"^(\d{4})Q([1-4])$"), "{0}-Q{1}"),
    "M": (re.compile(r"^(\d{4})M(\d{2})$"), "{0}-{1}"),
}


@register_provider
class WorldBankProvider(Provider):
    name = "worldbank"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or make_client(timeout=90.0)  # API is occasionally very slow

    def fetch(
        self,
        codes: Mapping[str, str],
        frequency: Frequency,
        params: Mapping[str, Any],
        since: str | None = None,
    ) -> pd.DataFrame:
        if frequency not in _DATE_FORMATS:
            raise ProviderError(f"worldbank: unsupported frequency '{frequency}'")
        country = params.get("country", "CHN")
        # No server-side `date=` filter: it makes the API ~100x slower, and the
        # full history is small. `since` is applied client-side below.
        query: dict[str, Any] = {"format": "json", "per_page": 20000}

        records: list[tuple[str, str, float]] = []
        for series_id, code in codes.items():
            for row in self._rows(BASE_URL.format(country=country, code=code), query):
                if row.get("value") is None:
                    continue
                period = self._period(str(row.get("date")), frequency, code)
                if since and period < since:
                    continue
                records.append((series_id, period, float(row["value"])))

        df = pd.DataFrame(records, columns=OBS_COLUMNS)
        df["value"] = df["value"].astype(float)
        return df.sort_values(["series_id", "period"], ignore_index=True)

    def _rows(self, url: str, query: dict[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        page, pages = 1, 1
        while page <= pages:
            payload = get_json(self._client, url, {**query, "page": page})
            if not isinstance(payload, list) or not payload:
                raise ProviderError(f"worldbank: unexpected response from {url}: {str(payload)[:200]}")
            if len(payload) < 2:
                msgs = payload[0].get("message") if isinstance(payload[0], dict) else None
                detail = "; ".join(f"{m.get('key')}: {m.get('value')}" for m in msgs or []) or str(payload[0])[:200]
                raise ProviderError(f"worldbank error for {url}: {detail}")
            meta, data = payload[0], payload[1]
            rows.extend(data or [])
            pages = int(meta.get("pages") or 1)
            page += 1
        return rows

    @staticmethod
    def _period(raw: str, frequency: str, code: str) -> str:
        pattern, template = _DATE_FORMATS[frequency]
        m = pattern.match(raw)
        if not m:
            raise ProviderError(f"worldbank: {code}: date '{raw}' does not match frequency {frequency}")
        return template.format(*m.groups())
