from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest

from statapp.models import OBS_COLUMNS
from statapp.providers import nbs as nbs_mod
from statapp.providers.base import ProviderError, get_provider
from statapp.providers.http import _post
from statapp.providers.nbs import NbsProvider

FIX = Path(__file__).parent / "fixtures" / "nbs"
RATES, POP = "ffed4267bba24830beea5991d4c9bcfc", "6331ad868e8b4f55b8e9b6e765609ce1"
BIRTH = f"{RATES}/3d4006d356d94bdd9d75700b9788e230"
DEATH = f"{RATES}/ee4b8be1ad68498e81d9ecddf4d4f2de"
GROWTH = f"{RATES}/3969129b26a846968a7dddff5f326f55"
TOTAL = f"{POP}/806083491dbe46a08995783945a30b9d"
CPI = "809d2522b0fe4be89142650341b19083/4ae9047687934a6390984c21d6ddab96"
GDPQ = "28d936104e304aa191e338eb82b6dc09/d22612f09aeb4241bc557ef0ac61b3ba"


def fx(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(nbs_mod, "_today", lambda: dt.date(2026, 5, 20))


def provider(handler=None, calls: list | None = None) -> NbsProvider:
    fixtures = {RATES: "data_rates.json", POP: "data_total_pop.json"}

    def default(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if calls is not None:
            calls.append(body)
        return httpx.Response(200, json=fx(fixtures[body["cid"]]))

    return NbsProvider(client=httpx.Client(transport=httpx.MockTransport(handler or default)))


def test_request_body_grouped_by_catalog():
    calls: list = []
    df = provider(calls=calls).fetch(
        {"b": BIRTH, "d": DEATH, "g": GROWTH, "t": TOTAL}, "A", {}, since="2020"
    )
    assert len(calls) == 2  # one POST per catalog
    by_cid = {c["cid"]: c for c in calls}
    rates = by_cid[RATES]
    assert rates["indicatorIds"] == [c.split("/")[1] for c in (BIRTH, DEATH, GROWTH)]
    assert rates["das"] == [{"text": "全国", "value": "000000000000"}]
    assert rates["rootId"] == "884c062607104a91967b22742537f44f"
    assert rates["dts"] == ["2020YY-2026YY"] and rates["showType"] == "1" and rates["daCatalogId"] == ""
    assert by_cid[POP]["indicatorIds"] == [TOTAL.split("/")[1]]
    assert set(df["series_id"]) == {"b", "d", "g", "t"}


def test_request_headers_and_url():
    seen: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=fx("data_total_pop.json"))

    provider(handler).fetch({"t": TOTAL}, "A", {})
    r = seen[0]
    assert r.method == "POST" and r.url.path.endswith("/external/stream/esData")
    assert r.headers["referer"].startswith("https://data.stats.gov.cn/")


def test_parses_values_and_periods():
    df = provider().fetch({"b": BIRTH, "d": DEATH}, "A", {}, since="2020")
    assert list(df.columns) == OBS_COLUMNS and df["value"].dtype == float
    got = {(r.series_id, r.period): r.value for r in df.itertuples()}
    assert got[("b", "2025")] == 5.63 and got[("d", "2025")] == 8.04
    for _, g in df.groupby("series_id"):
        assert g["period"].is_monotonic_increasing
    assert all(len(p) == 4 and p.isdigit() for p in df["period"])


def test_region_params_and_root_override():
    calls: list = []
    provider(calls=calls).fetch(
        {"b": BIRTH}, "A", {"region": "110000000000", "region_name": "北京", "root_id": "ROOT"}
    )
    assert calls[0]["das"] == [{"text": "北京", "value": "110000000000"}]
    assert calls[0]["rootId"] == "ROOT"


def test_other_region_rows_ignored():
    payload = {"success": True, "data": [{"code": "2024YY", "values": [
        {"_id": "I", "value": "1", "da": "000000000000"}, {"_id": "I", "value": "2", "da": "110000000000"}]}]}
    p = provider(lambda r: httpx.Response(200, json=payload))
    df = p.fetch({"x": "C/I"}, "A", {})
    assert list(df["value"]) == [1.0]


def test_empty_and_missing_values_dropped():
    payload = {"success": True, "data": [
        {"code": "2026YY", "values": [{"_id": "I", "value": "", "da": "000000000000"}]},
        {"code": "2025YY", "values": []},
        {"code": "2024YY", "values": [{"_id": "I", "da": "000000000000"}]},
        {"code": "2023YY", "values": [{"_id": "I", "value": "-", "da": "000000000000"}]},
        {"code": "2022YY", "values": [{"_id": "I", "value": "7.5", "da": "000000000000"}]},
    ]}
    df = provider(lambda r: httpx.Response(200, json=payload)).fetch({"x": "C/I"}, "A", {})
    assert list(df["period"]) == ["2022"] and list(df["value"]) == [7.5]


def test_all_empty_gives_empty_frame():
    p = provider(lambda r: httpx.Response(200, json={"success": True, "data": []}))
    df = p.fetch({"x": "C/I"}, "A", {})
    assert df.empty and list(df.columns) == OBS_COLUMNS and df["value"].dtype == float


def test_since_filter_and_dts_start():
    calls: list = []
    df = provider(calls=calls).fetch({"b": BIRTH}, "A", {}, since="2024")
    assert calls[0]["dts"] == ["2024YY-2026YY"]
    assert list(df["period"]) == ["2024", "2025"]


def test_since_filter_is_client_side_too():
    # Server returned more than asked for: still filtered.
    df = provider().fetch({"b": BIRTH}, "A", {}, since="2023")
    assert df["period"].min() == "2023"


def test_default_and_custom_start():
    calls: list = []
    p = provider(calls=calls)
    p.fetch({"b": BIRTH}, "A", {})
    p.fetch({"b": BIRTH}, "A", {"start": 1990})
    assert calls[0]["dts"] == ["1949YY-2026YY"] and calls[1]["dts"] == ["1990YY-2026YY"]


def test_monthly():
    calls: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        return httpx.Response(200, json=fx("data_cpi_monthly.json"))

    df = provider(handler).fetch({"cpi": CPI}, "M", {}, since="2025-11")
    assert calls[0]["dts"] == ["202511MM-202605MM"]
    assert calls[0]["rootId"] == "fc982599aa684be7969d7b90b1bd0e84"
    assert list(df["period"]) == ["2025-11", "2025-12"]
    assert list(df["value"]) == [100.7, 100.8]


def test_monthly_default_start():
    calls: list = []
    provider(lambda r: (calls.append(json.loads(r.content)), httpx.Response(200, json={"success": True, "data": []}))[1]
             ).fetch({"cpi": CPI}, "M", {})
    assert calls[0]["dts"] == ["199001MM-202605MM"]


def test_quarterly():
    calls: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        return httpx.Response(200, json=fx("data_gdp_quarterly.json"))

    df = provider(handler).fetch({"gdp": GDPQ}, "Q", {}, since="2025-Q3")
    assert calls[0]["dts"] == ["202503SS-202602SS"]
    assert calls[0]["rootId"] == "a94b8b7365a94874968cabbe392cf679"
    assert list(df["period"]) == ["2025-Q3", "2025-Q4"]


def test_period_code_must_match_frequency():
    p = provider(lambda r: httpx.Response(200, json=fx("data_cpi_monthly.json")))
    with pytest.raises(ProviderError, match="does not match"):
        p.fetch({"cpi": CPI}, "A", {})


@pytest.mark.parametrize("code", ["justone", "a/", "/b", "a/b/c", ""])
def test_malformed_code(code):
    def boom(request):  # pragma: no cover
        raise AssertionError("no request expected")

    with pytest.raises(ProviderError, match="catalog_id"):
        provider(boom).fetch({"x": code}, "A", {})


def test_success_false():
    p = provider(lambda r: httpx.Response(200, json={"success": False, "state": 50000, "message": "boom", "data": None}))
    with pytest.raises(ProviderError, match="boom"):
        p.fetch({"x": "C/I"}, "A", {})


@pytest.mark.parametrize("payload", [[], {"success": True}, {"success": True, "data": {"a": 1}}, {"data": [1]}])
def test_unexpected_shape(payload):
    p = provider(lambda r: httpx.Response(200, json=payload))
    with pytest.raises(ProviderError, match="unexpected"):
        p.fetch({"x": "C/I"}, "A", {})


def test_http_500_bad_dts(monkeypatch):
    monkeypatch.setattr(_post.retry, "sleep", lambda s: None)  # skip backoff
    n = []

    def handler(request):
        n.append(1)
        return httpx.Response(500, text=(FIX / "error_bad_dts.json").read_text(encoding="utf-8"))

    with pytest.raises(ProviderError, match="500|retries"):
        provider(handler).fetch({"x": BIRTH}, "A", {})
    assert len(n) == 3  # retried


def test_http_404():
    p = provider(lambda r: httpx.Response(404, text="nope"))
    with pytest.raises(ProviderError, match="404"):
        p.fetch({"x": "C/I"}, "A", {})


def test_catalog_helpers():
    from statapp.providers.nbs.__main__ import indicator_list, tree_nodes

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("queryIndexTreeAsync"):
            assert request.url.params["code"] == "3"
            assert request.url.params["pid"] == "884c062607104a91967b22742537f44f"
            return httpx.Response(200, json=fx("tree_root.json"))
        assert request.url.params["cid"] == RATES
        return httpx.Response(200, json=fx("indicators_rates.json"))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert all("_id" in n and "name" in n for n in tree_nodes(client, None, "A"))
    assert [i["_id"] for i in indicator_list(client, RATES)][0] == "3d4006d356d94bdd9d75700b9788e230"


def test_registry():
    assert isinstance(get_provider("nbs"), NbsProvider)


@pytest.mark.network
def test_live_api():
    df = NbsProvider().fetch({"birth": BIRTH, "death": DEATH}, "A", {}, since="2024")
    got = {(r.series_id, r.period): r.value for r in df.itertuples()}
    print("LIVE", got)
    assert got[("birth", "2025")] == 5.63
    assert got[("death", "2025")] == 8.04
