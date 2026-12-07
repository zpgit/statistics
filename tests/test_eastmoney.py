from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from statapp.models import OBS_COLUMNS
from statapp.providers import eastmoney  # noqa: F401  (registers the provider)
from statapp.providers.base import ProviderError, get_provider
from statapp.providers.eastmoney import EastmoneyProvider

FIX = Path(__file__).parent / "fixtures" / "eastmoney"
CODES = {"yoy": "NATIONAL_SAME", "mom": "NATIONAL_SEQUENTIAL"}
PARAMS = {"report": "RPT_ECONOMY_CPI"}


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def make(pages: dict[int, dict], requests: list[httpx.Request] | None = None) -> EastmoneyProvider:
    """Provider whose transport serves `pages` by pageNumber (fixture `pages` count is overridden)."""

    def handler(req: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(req)
        payload = pages[int(req.url.params["pageNumber"])]
        if payload.get("result"):
            payload = {**payload, "result": {**payload["result"], "pages": len(pages)}}
        return httpx.Response(200, json=payload)

    return EastmoneyProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))


def two_pages() -> dict[int, dict]:
    return {1: load("cpi_page1.json"), 2: load("cpi_page2.json")}


def test_monthly_periods_values_and_pagination():
    reqs: list[httpx.Request] = []
    df = make(two_pages(), reqs).fetch(CODES, "M", PARAMS)
    assert list(df.columns) == OBS_COLUMNS
    assert [r.url.params["pageNumber"] for r in reqs] == ["1", "2"]
    assert reqs[0].url.params["columns"] == "REPORT_DATE,NATIONAL_SAME,NATIONAL_SEQUENTIAL"
    assert reqs[0].url.params["reportName"] == "RPT_ECONOMY_CPI"
    assert "filter" not in reqs[0].url.params
    assert sorted(df[df.series_id == "yoy"].period) == [f"2026-{m:02d}" for m in range(5, 11)]
    assert len(df) == 12
    assert df.value.dtype == float
    assert df.set_index(["series_id", "period"]).value["yoy", "2026-07"] == 0.5
    assert df.set_index(["series_id", "period"]).value["mom", "2026-06"] == -0.3
    assert df.equals(df.sort_values(["series_id", "period"], ignore_index=True))


def test_quarterly_and_annual_periods():
    q = make(two_pages()).fetch({"yoy": "NATIONAL_SAME"}, "Q", PARAMS)
    assert q.period.tolist() == ["2026-Q2", "2026-Q3", "2026-Q4"]
    assert q.value.tolist() == [1.0, 0.9, 0.7]  # first (latest) month of each quarter wins
    a = make(two_pages()).fetch({"yoy": "NATIONAL_SAME"}, "A", PARAMS)
    assert a.period.tolist() == ["2026"]


def test_nulls_and_non_numeric_dropped():
    p1 = load("cpi_page1.json")
    rows = p1["result"]["data"]
    rows[0]["NATIONAL_SAME"] = None
    rows[1]["NATIONAL_SAME"] = "--"
    del rows[2]["NATIONAL_SEQUENTIAL"]
    df = make({1: p1}).fetch(CODES, "M", PARAMS)
    keys = set(zip(df.series_id, df.period))
    assert ("yoy", "2026-10") not in keys and ("yoy", "2026-09") not in keys
    assert ("mom", "2026-10") in keys and ("mom", "2026-08") not in keys
    assert ("yoy", "2026-08") in keys


def test_since_sends_filter_and_limits_periods():
    reqs: list[httpx.Request] = []
    df = make({1: load("cpi_since.json")}, reqs).fetch(CODES, "M", PARAMS, since="2026-09")
    assert reqs[0].url.params["filter"] == "(REPORT_DATE>='2026-09-01')"
    assert set(df.period) == {"2026-09", "2026-10"}  # client-side guard on top of server filter


def test_since_quarter_filter_date():
    reqs: list[httpx.Request] = []
    make({1: load("cpi_since.json")}, reqs).fetch(CODES, "Q", PARAMS, since="2026-Q3")
    assert reqs[0].url.params["filter"] == "(REPORT_DATE>='2026-07-01')"


def test_duplicates_keep_first():
    p1 = load("cpi_page1.json")
    dup = dict(p1["result"]["data"][0], NATIONAL_SAME=99.0)
    p1["result"]["data"].append(dup)
    df = make({1: p1}).fetch({"yoy": "NATIONAL_SAME"}, "M", PARAMS)
    assert len(df) == 3
    assert df.set_index("period").value["2026-10"] == 0.7


def test_empty_result_gives_empty_frame():
    empty = {"version": None, "result": None, "success": False, "message": "no data", "code": 9201}
    df = make({1: empty}).fetch(CODES, "M", PARAMS, since="2030-01")
    assert df.empty and list(df.columns) == OBS_COLUMNS


def test_missing_report_param():
    with pytest.raises(ProviderError, match="report"):
        make({1: load("cpi_page1.json")}).fetch(CODES, "M", {})


def test_error_payload():
    with pytest.raises(ProviderError, match="RPT_NOPE"):
        make({1: load("error_invalid_report.json")}).fetch(CODES, "M", PARAMS)


def test_unknown_code():
    with pytest.raises(ProviderError, match="NOPE_COL"):
        make({1: load("cpi_page1.json")}).fetch({"x": "NOPE_COL"}, "M", PARAMS)


def test_registry_lookup():
    assert isinstance(get_provider("eastmoney"), EastmoneyProvider)


@pytest.mark.network
def test_live_cpi():
    df = EastmoneyProvider().fetch(CODES, "M", PARAMS, since="2025-01")
    assert not df.empty and df.period.min() >= "2025-01"
    assert set(df.series_id) == {"yoy", "mom"}
