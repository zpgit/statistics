from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from statapp.loader import DEFAULT_DATASET_DIR, load_dataset
from statapp.models import OBS_COLUMNS
from statapp.providers import tencent_kline  # noqa: F401  (registers the provider)
from statapp.providers.base import ProviderError, get_provider
from statapp.providers.tencent_kline import TencentKlineProvider

FIX = Path(__file__).parent / "fixtures" / "tencent_kline"
CODES = {"close": "close", "vol": "volume"}
PARAMS = {"symbol": "sh000001"}


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def make(payload: dict, requests: list[httpx.Request] | None = None) -> TencentKlineProvider:
    def handler(req: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(req)
        return httpx.Response(200, json=payload)

    return TencentKlineProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))


def bars(*rows: list, key: str = "month", symbol: str = "sh000001") -> dict:
    return {"code": 0, "msg": "", "data": {symbol: {key: list(rows)}}}


def test_monthly_request_and_values():
    reqs: list[httpx.Request] = []
    df = make(load("sse_monthly.json"), reqs).fetch(CODES, "M", PARAMS)
    assert reqs[0].url.params["param"] == "sh000001,month,,,1000,"
    assert list(df.columns) == OBS_COLUMNS
    assert df.value.dtype == float
    assert df.equals(df.sort_values(["series_id", "period"], ignore_index=True))
    idx = df.set_index(["series_id", "period"]).value
    assert idx["close", "2026-11"] == 3674.49
    assert idx["vol", "2026-11"] == 10437702831.0
    assert idx["close", "2026-12"] == 3600.62
    assert df[df.series_id == "close"].period.tolist()[:2] == ["2026-07", "2026-08"]


def test_all_fields():
    codes = {c: c for c in ("open", "close", "high", "low", "volume")}
    df = make(load("sse_monthly.json")).fetch(codes, "M", PARAMS)
    idx = df.set_index(["series_id", "period"]).value
    assert (idx["open", "2026-11"], idx["high", "2026-11"], idx["low", "2026-11"]) == (3614.31, 3701.59, 3455.04)


def test_adjust_uses_prefixed_key():
    reqs: list[httpx.Request] = []
    df = make(load("stock_qfq.json"), reqs).fetch(
        {"c": "close"}, "M", {"symbol": "sh600000", "adjust": "qfq"}
    )
    assert reqs[0].url.params["param"] == "sh600000,month,,,1000,qfq"
    assert df.period.tolist()[-1] == "2026-12" and not df.empty


def test_bad_adjust():
    with pytest.raises(ProviderError, match="adjust"):
        make(load("sse_monthly.json")).fetch(CODES, "M", {**PARAMS, "adjust": "xyz"})


def test_since_sets_start_and_filters():
    reqs: list[httpx.Request] = []
    df = make(load("sse_monthly.json"), reqs).fetch(CODES, "M", PARAMS, since="2026-09")
    assert reqs[0].url.params["param"] == "sh000001,month,2026-09-01,,1000,"
    assert df.period.min() == "2026-09"


def test_start_param_drops_early_bars_and_yields_to_later_since():
    reqs: list[httpx.Request] = []
    p = {**PARAMS, "start": "2026-10"}
    df = make(load("sse_monthly.json"), reqs).fetch(CODES, "M", p)
    assert reqs[0].url.params["param"] == "sh000001,month,2026-10-01,,1000,"
    assert df.period.min() == "2026-10"
    df = make(load("sse_monthly.json"), reqs).fetch(CODES, "M", p, since="2026-11")
    assert reqs[1].url.params["param"] == "sh000001,month,2026-11-01,,1000,"
    assert df.period.min() == "2026-11"


def test_quarterly_and_annual_unsupported():
    for freq in ("Q", "A"):
        with pytest.raises(ProviderError, match="monthly"):
            make(load("sse_monthly.json")).fetch(CODES, freq, PARAMS)


def test_missing_values_skipped():
    payload = bars(
        ["2026-01-30", "1", "100", "1", "1", "5"],
        ["2026-02-27", "1", "", "1", "1", "6"],
        ["bad-row"],
        "junk",
        ["2026-03-31", "1", "300"],
    )
    df = make(payload).fetch(CODES, "M", PARAMS)
    assert set(zip(df.series_id, df.period)) == {
        ("close", "2026-01"), ("vol", "2026-01"), ("vol", "2026-02"), ("close", "2026-03"),
    }


def test_extra_trailing_columns_ignored():
    payload = bars(["2026-01-30", "1", "100", "1", "1", "5", {"nd": "x"}])
    df = make(payload).fetch(CODES, "M", PARAMS)
    assert df.value.tolist() == [100.0, 5.0]


def test_duplicate_period_keeps_last_bar():
    payload = bars(["2026-01-15", "1", "10", "1", "1", "1"], ["2026-01-30", "1", "20", "1", "1", "1"])
    df = make(payload).fetch({"c": "close"}, "M", PARAMS)
    assert df.value.tolist() == [20.0]


def test_unknown_code():
    with pytest.raises(ProviderError, match="nope"):
        make(load("sse_monthly.json")).fetch({"x": "nope"}, "M", PARAMS)


def test_missing_symbol():
    with pytest.raises(ProviderError, match="symbol"):
        make(load("sse_monthly.json")).fetch(CODES, "M", {})


def test_empty_bars_for_invalid_symbol():
    with pytest.raises(ProviderError, match="sh999999"):
        make(load("error_invalid_symbol.json")).fetch(CODES, "M", {"symbol": "sh999999"})


def test_bad_params_code():
    with pytest.raises(ProviderError, match="bad params"):
        make(load("error_quarter.json")).fetch(CODES, "M", PARAMS)


def test_http_error():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404, text="nope")))
    with pytest.raises(ProviderError, match="404"):
        TencentKlineProvider(client=client).fetch(CODES, "M", PARAMS)


def test_registry_lookup():
    assert isinstance(get_provider("tencent_kline"), TencentKlineProvider)


def test_sse_yaml_loads_and_uses_valid_codes():
    ds = load_dataset(DEFAULT_DATASET_DIR / "sse_composite.yaml")
    assert ds.id == "sse_composite" and ds.provider == "tencent_kline" and ds.frequency == "M"
    assert ds.params == {"symbol": "sh000001", "start": "1993-01"}
    by = {s.id: s for s in ds.series}
    assert "amount" not in by and by["volume"].scale == 1.0e-6 and by["change_pct"].is_derived
    df = make(load("sse_monthly.json")).fetch(ds.codes(), "M", ds.params)
    assert set(df.series_id) == {s.id for s in ds.fetched_series()}
    fb = ds.fallback
    assert fb.provider == "eastmoney_kline" and fb.params == {"secid": "1.000001"}
    assert fb.codes == {"close": "close", "high": "high", "low": "low", "volume": "volume"}
    assert fb.scales == {"volume": 1.0e-6}


@pytest.mark.network
def test_live_sse_monthly():
    df = TencentKlineProvider().fetch(CODES, "M", PARAMS, since="2025-01")
    assert not df.empty and df.period.min() >= "2025-01"
    assert set(df.series_id) == {"close", "vol"}
