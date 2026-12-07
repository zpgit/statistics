from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from statapp.loader import DEFAULT_DATASET_DIR, load_dataset
from statapp.models import OBS_COLUMNS
from statapp.providers import eastmoney_kline  # noqa: F401  (registers the provider)
from statapp.providers.base import ProviderError, get_provider
from statapp.providers.eastmoney_kline import EastmoneyKlineProvider

FIX = Path(__file__).parent / "fixtures" / "eastmoney_kline"
CODES = {"close": "close", "chg": "change_pct"}
PARAMS = {"secid": "1.000001"}


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def make(payload: dict, requests: list[httpx.Request] | None = None) -> EastmoneyKlineProvider:
    def handler(req: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(req)
        return httpx.Response(200, json=payload)

    return EastmoneyKlineProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))


def bars(*lines: str) -> dict:
    return {"rc": 0, "data": {"code": "000001", "klines": list(lines)}}


def test_monthly_request_and_values():
    reqs: list[httpx.Request] = []
    df = make(load("sse_monthly.json"), reqs).fetch(CODES, "M", PARAMS)
    q = reqs[0].url.params
    assert q["secid"] == "1.000001" and q["klt"] == "103" and q["beg"] == "0" and q["fqt"] == "0"
    assert q["fields2"] == "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
    assert list(df.columns) == OBS_COLUMNS
    assert df.value.dtype == float
    assert df.equals(df.sort_values(["series_id", "period"], ignore_index=True))
    idx = df.set_index(["series_id", "period"]).value
    assert idx["close", "2026-01"] == 4117.95
    assert idx["chg", "2026-03"] == -6.51
    assert sorted(df[df.series_id == "close"].period)[:2] == ["2026-01", "2026-02"]


def test_adjust_param_sets_fqt():
    reqs: list[httpx.Request] = []
    make(load("sse_monthly.json"), reqs).fetch(CODES, "M", {**PARAMS, "adjust": 1})
    assert reqs[0].url.params["fqt"] == "1"


def test_quarterly_and_annual_periods():
    reqs: list[httpx.Request] = []
    q = make(load("sse_quarterly.json"), reqs).fetch({"c": "close"}, "Q", PARAMS)
    assert reqs[0].url.params["klt"] == "104"
    assert q.period.tolist() == [
        "2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4",
    ]
    reqs.clear()
    a = make(load("sse_annual.json"), reqs).fetch({"c": "close"}, "A", PARAMS)
    assert reqs[0].url.params["klt"] == "106"
    assert a.period.tolist() == ["2023", "2024", "2025", "2026"]
    assert a.value.tolist()[-1] == 3600.62


def test_since_sets_beg_and_filters():
    reqs: list[httpx.Request] = []
    df = make(load("sse_monthly.json"), reqs).fetch(CODES, "M", PARAMS, since="2026-09")
    assert reqs[0].url.params["beg"] == "20260901"
    assert df.period.min() == "2026-09"
    make(load("sse_quarterly.json"), reqs).fetch(CODES, "Q", PARAMS, since="2026-Q3")
    assert reqs[1].url.params["beg"] == "20260701"
    make(load("sse_annual.json"), reqs).fetch(CODES, "A", PARAMS, since="2025")
    assert reqs[2].url.params["beg"] == "20250101"


def test_missing_values_skipped():
    payload = bars(
        "2026-01-30,1,100,1,1,1,1,0,-,0,0",
        "2026-02-27,1,,1,1,1,1,0,2.5,0,0",
        "bad-line",
        "2026-03-31,1,300",
    )
    df = make(payload).fetch(CODES, "M", PARAMS)
    keys = set(zip(df.series_id, df.period))
    assert keys == {("close", "2026-01"), ("chg", "2026-02"), ("close", "2026-03")}


def test_duplicate_period_keeps_last_bar():
    payload = bars("2026-01-15,1,10,1,1,1,1,0,0,0,0", "2026-01-30,1,20,1,1,1,1,0,0,0,0")
    df = make(payload).fetch({"c": "close"}, "M", PARAMS)
    assert df.value.tolist() == [20.0]


def test_unknown_code():
    with pytest.raises(ProviderError, match="nope"):
        make(load("sse_monthly.json")).fetch({"x": "nope"}, "M", PARAMS)


def test_missing_secid():
    with pytest.raises(ProviderError, match="secid"):
        make(load("sse_monthly.json")).fetch(CODES, "M", {})


def test_null_data_for_invalid_secid():
    with pytest.raises(ProviderError, match="1.999999"):
        make(load("error_invalid_secid.json")).fetch(CODES, "M", {"secid": "1.999999"})


def test_http_error():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404, text="nope")))
    with pytest.raises(ProviderError, match="404"):
        EastmoneyKlineProvider(client=client).fetch(CODES, "M", PARAMS)


def test_registry_lookup():
    assert isinstance(get_provider("eastmoney_kline"), EastmoneyKlineProvider)


def test_sse_yaml_loads_and_uses_valid_codes():
    ds = load_dataset(DEFAULT_DATASET_DIR / "sse_composite.yaml")
    assert ds.id == "sse_composite" and ds.provider == "eastmoney_kline" and ds.frequency == "M"
    assert ds.params == {"secid": "1.000001"}
    by = {s.id: s for s in ds.series}
    assert by["amount"].scale == 1.0e-8
    df = make(load("sse_monthly.json")).fetch({s.id: s.code for s in ds.series}, "M", ds.params)
    assert set(df.series_id) == set(by)


@pytest.mark.network
def test_live_sse_monthly():
    df = EastmoneyKlineProvider().fetch(CODES, "M", PARAMS, since="2025-01")
    assert not df.empty and df.period.min() >= "2025-01"
    assert set(df.series_id) == {"close", "chg"}
