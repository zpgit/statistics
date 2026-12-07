from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from statapp.models import OBS_COLUMNS
from statapp.providers.base import ProviderError, get_provider
from statapp.providers.worldbank import WorldBankProvider

FIX = Path(__file__).parent / "fixtures" / "worldbank"
FILES = {
    "SP.POP.TOTL": "pop_total.json",
    "SP.DYN.CBRT.IN": "birth_rate.json",
    "XX.NOT.REAL": "error_invalid_indicator.json",
}


def load(code: str, single_page: bool = True):
    data = json.loads((FIX / FILES[code]).read_text(encoding="utf-8"))
    if single_page and len(data) == 2:
        data[0]["pages"] = 1
    return data


def provider(handler=None, calls: list | None = None) -> WorldBankProvider:
    def default(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        code = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=load(code))

    return WorldBankProvider(client=httpx.Client(transport=httpx.MockTransport(handler or default)))


def test_parses_values_and_periods():
    df = provider().fetch({"pop": "SP.POP.TOTL"}, "A", {"country": "CHN"})
    assert list(df.columns) == OBS_COLUMNS
    assert df["value"].dtype == float
    assert df["period"].is_monotonic_increasing
    assert set(df["series_id"]) == {"pop"}
    assert all(len(p) == 4 and p.isdigit() for p in df["period"])
    raw = {r["date"]: r["value"] for r in load("SP.POP.TOTL")[1] if r["value"] is not None}
    assert dict(zip(df["period"], df["value"])) == {k: float(v) for k, v in raw.items()}


def test_drops_nulls():
    rows = load("SP.DYN.CBRT.IN")[1]
    assert any(r["value"] is None for r in rows)
    df = provider().fetch({"cbr": "SP.DYN.CBRT.IN"}, "A", {})
    assert len(df) == sum(r["value"] is not None for r in rows)
    assert not df["value"].isna().any()


def test_multiple_series_sorted():
    calls: list = []
    df = provider(calls=calls).fetch({"b": "SP.DYN.CBRT.IN", "a": "SP.POP.TOTL"}, "A", {"country": "IND"})
    assert list(df["series_id"].unique()) == ["a", "b"]
    assert len(calls) == 2
    assert "/country/IND/indicator/" in str(calls[0].url)
    q = calls[0].url.params
    assert q["format"] == "json" and q["per_page"] == "20000"


def test_since_filter_client_side():
    calls: list = []
    full = provider().fetch({"pop": "SP.POP.TOTL"}, "A", {})
    cut = sorted(full["period"])[2]
    df = provider(calls=calls).fetch({"pop": "SP.POP.TOTL"}, "A", {}, since=cut)
    assert df["period"].min() == cut and len(df) == len(full) - 2
    assert "date" not in calls[0].url.params


def test_pagination():
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        row = {"date": str(2020 + page), "value": float(page)}
        meta = {"page": page, "pages": 2, "per_page": 1, "total": 2}
        return httpx.Response(200, json=[meta, [row]])

    df = provider(handler).fetch({"x": "A.B"}, "A", {})
    assert list(df["period"]) == ["2021", "2022"]


def test_quarterly_and_monthly_formats():
    def handler(request: httpx.Request) -> httpx.Response:
        d = "2024Q1" if "Q.CODE" in request.url.path else "2024M01"
        return httpx.Response(200, json=[{"pages": 1}, [{"date": d, "value": 1}]])

    p = provider(handler)
    assert list(p.fetch({"x": "Q.CODE"}, "Q", {})["period"]) == ["2024-Q1"]
    assert list(p.fetch({"x": "M.CODE"}, "M", {})["period"]) == ["2024-01"]
    with pytest.raises(ProviderError, match="does not match"):
        p.fetch({"x": "M.CODE"}, "A", {})


def test_null_rows_gives_empty_frame():
    p = provider(lambda r: httpx.Response(200, json=[{"pages": 0}, None]))
    df = p.fetch({"x": "A.B"}, "A", {})
    assert df.empty and list(df.columns) == OBS_COLUMNS


def test_error_payload():
    with pytest.raises(ProviderError, match="not valid"):
        provider().fetch({"x": "XX.NOT.REAL"}, "A", {})


def test_http_404():
    p = provider(lambda r: httpx.Response(404, text="nope"))
    with pytest.raises(ProviderError, match="404"):
        p.fetch({"x": "SP.POP.TOTL"}, "A", {})


def test_registry():
    assert isinstance(get_provider("worldbank"), WorldBankProvider)


@pytest.mark.network
def test_live_api():
    codes = {"pop": "SP.POP.TOTL", "cbr": "SP.DYN.CBRT.IN", "cdr": "SP.DYN.CDRT.IN"}
    df = WorldBankProvider().fetch(codes, "A", {"country": "CHN"}, since="2015")
    assert set(df["series_id"]) == set(codes)
    for sid, g in df.groupby("series_id"):
        last = g.iloc[-1]
        print(f"LIVE {sid}: {last['period']} = {last['value']}")
    assert df["period"].min() >= "2015"
