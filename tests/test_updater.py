from __future__ import annotations

import pandas as pd
import pytest

from statapp import db
from statapp.loader import load_datasets
from statapp.models import OBS_COLUMNS, DatasetDef, FallbackDef, SeriesDef
from statapp.providers import Provider, ProviderError
from statapp.updater import update_all, update_dataset


def frame(rows):
    return pd.DataFrame(rows, columns=OBS_COLUMNS)


class Fake(Provider):
    name = "fake"

    def __init__(self, data=None, error=None):
        self.data, self.error, self.calls = data, error, []

    def fetch(self, codes, frequency, params, since=None):
        self.calls.append({"codes": dict(codes), "since": since})
        if self.error:
            raise self.error
        return self.data(since) if callable(self.data) else self.data


def factory(**providers):
    return lambda name: providers[name]


def make_ds(freq="A", fallback=None, ds_id="d1"):
    return DatasetDef(
        id=ds_id, name="D", provider="p", frequency=freq, fallback=fallback,
        series=(
            SeriesDef("x", "X", "u", code="X"),
            SeriesDef("dx", "dX", "u", derived="x - lag(x, 1)"),
        ),
    )


def vals(conn, sid, ds="d1"):
    df = db.get_observations(conn, ds, [sid])
    return dict(zip(df["period"], df["value"]))


@pytest.fixture
def conn():
    return db.connect(":memory:")


def test_first_run_full_then_incremental_annual(conn):
    ds = make_ds("A")
    p = Fake(frame([("x", "2020", 1.0), ("x", "2021", 3.0), ("x", "2022", 6.0)]))
    r = update_dataset(conn, ds, provider_factory=factory(p=p))
    assert p.calls[0]["since"] is None
    assert r.status == "ok" and r.provider == "p" and not r.used_fallback
    assert r.rows == 3 + 2 and r.latest_period == "2022"
    assert db.list_datasets(conn)[0]["last_updated"]
    p.data = frame([("x", "2023", 10.0)])
    r = update_dataset(conn, ds, provider_factory=factory(p=p))
    assert p.calls[1]["since"] == "2019"  # 2022 - 3
    # derived uses full history (lag) although only 2023 was fetched
    assert vals(conn, "dx") == {"2021": 2.0, "2022": 3.0, "2023": 4.0}
    assert r.latest_period == "2023"


def test_incremental_monthly_and_overlap_and_full(conn):
    ds = make_ds("M")
    p = Fake(frame([("x", "2026-01", 1.0), ("x", "2026-02", 2.0)]))
    update_dataset(conn, ds, provider_factory=factory(p=p))
    update_dataset(conn, ds, provider_factory=factory(p=p))
    assert p.calls[1]["since"] == "2025-02"
    update_dataset(conn, ds, overlap=1, provider_factory=factory(p=p))
    assert p.calls[2]["since"] == "2026-01"
    update_dataset(conn, ds, full=True, provider_factory=factory(p=p))
    assert p.calls[3]["since"] is None


def test_revision_overwrites(conn):
    ds = make_ds("A")
    p = Fake(frame([("x", "2020", 1.0), ("x", "2021", 3.0)]))
    update_dataset(conn, ds, provider_factory=factory(p=p))
    p.data = frame([("x", "2021", 5.0)])
    update_dataset(conn, ds, provider_factory=factory(p=p))
    assert vals(conn, "x") == {"2020": 1.0, "2021": 5.0}
    assert vals(conn, "dx") == {"2021": 4.0}


def test_empty_fetch_is_ok(conn):
    r = update_dataset(conn, make_ds(), provider_factory=factory(p=Fake(frame([]))))
    assert r.status == "ok" and r.rows == 0 and r.latest_period is None


def test_fallback_used_with_scale(conn):
    fb = FallbackDef(provider="q", codes={"x": "FX"}, scales={"x": 0.5})
    ds = make_ds("A", fallback=fb)
    p = Fake(error=ProviderError("boom"))
    q = Fake(frame([("x", "2020", 10.0), ("x", "2021", 20.0)]))
    r = update_dataset(conn, ds, provider_factory=factory(p=p, q=q))
    assert r.status == "ok" and r.used_fallback and r.provider == "q"
    assert "boom" in r.message
    assert q.calls[0]["codes"] == {"x": "FX"}
    assert vals(conn, "x") == {"2020": 5.0, "2021": 10.0}


def test_both_fail_leaves_data_untouched(conn):
    fb = FallbackDef(provider="q", codes={"x": "FX"})
    ds = make_ds("A", fallback=fb)
    ok = Fake(frame([("x", "2020", 1.0), ("x", "2021", 2.0)]))
    update_dataset(conn, ds, provider_factory=factory(p=ok))
    before = db.get_observations(conn, "d1")
    stamp = db.list_datasets(conn)[0]["last_updated"]
    p, q = Fake(error=ProviderError("primary down")), Fake(error=OSError("fallback down"))
    r = update_dataset(conn, ds, provider_factory=factory(p=p, q=q))
    assert r.status == "failed" and r.provider is None and r.rows == 0
    assert "primary down" in r.message and "fallback down" in r.message
    pd.testing.assert_frame_equal(db.get_observations(conn, "d1"), before)
    assert db.list_datasets(conn)[0]["last_updated"] == stamp
    row = conn.execute("SELECT status, message FROM update_log ORDER BY id DESC").fetchone()
    assert row["status"] == "failed" and "primary down" in row["message"]


@pytest.mark.parametrize("bad", [
    frame([("x", "2020", 1.0), ("nope", "2021", 2.0)]),
    frame([("x", "2020", 1.0), ("x", "2021-01", 2.0)]),
    pd.DataFrame({"series_id": ["x"], "period": ["2020"]}),
])
def test_invalid_frame_fails_without_writes(conn, bad):
    r = update_dataset(conn, make_ds("A"), provider_factory=factory(p=Fake(bad)))
    assert r.status == "failed"
    assert len(db.get_observations(conn, "d1")) == 0
    assert db.list_datasets(conn)[0]["last_updated"] is None
    assert conn.execute("SELECT status FROM update_log").fetchone()["status"] == "failed"


def test_update_all_continues_and_rejects_unknown(conn):
    a, b = make_ds("A", ds_id="a"), make_ds("A", ds_id="b")
    dss = {"a": a, "b": b}
    calls = []

    def fac(name):
        calls.append(name)
        return Fake(error=ProviderError("x")) if len(calls) == 1 else Fake(frame([("x", "2020", 1.0)]))

    res = update_all(conn, dss, provider_factory=fac)
    assert [(r.dataset_id, r.status) for r in res] == [("a", "failed"), ("b", "ok")]
    assert [r.dataset_id for r in update_all(conn, dss, only=["b"], provider_factory=fac)] == ["b"]
    with pytest.raises(ValueError, match="a, b|'a', 'b'"):
        update_all(conn, dss, only=["zzz"], provider_factory=fac)


@pytest.mark.network
def test_update_all_real(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    res = update_all(conn, load_datasets())
    assert {r.dataset_id: r.status for r in res} == {
        "china_cpi": "ok", "china_population": "ok", "sse_composite": "ok",
    }
    by = {r.dataset_id: r for r in res}
    assert by["china_cpi"].latest_period >= "2026-01"
    assert by["china_population"].latest_period >= "2022"


def test_fallback_http_status_error_does_not_crash():
    """Both sources raising httpx.HTTPStatusError must yield a clean 'failed' result."""
    import httpx

    from statapp import db as _db
    from statapp.models import DatasetDef, FallbackDef, SeriesDef
    from statapp.updater import update_dataset

    req = httpx.Request("GET", "https://example.invalid")
    resp = httpx.Response(500, request=req)

    class Boom:
        def fetch(self, *a, **k):
            raise httpx.HTTPStatusError("boom", request=req, response=resp)

    ds = DatasetDef(
        id="d", name="D", provider="p", frequency="A",
        series=(SeriesDef(id="a", name="A", unit="u", code="X"),),
        fallback=FallbackDef(provider="q", codes={"a": "Y"}),
    )
    conn = _db.connect(":memory:")
    res = update_dataset(conn, ds, provider_factory=lambda name: Boom())
    assert res.status == "failed" and "fallback 'q' failed" in res.message


def test_primary_series_scale_applied():
    import pandas as pd

    from statapp import db as _db
    from statapp.models import DatasetDef, SeriesDef
    from statapp.updater import update_dataset

    class P:
        def fetch(self, codes, frequency, params, since=None):
            return pd.DataFrame({"series_id": ["a"], "period": ["2025"], "value": [140000.0]})

    ds = DatasetDef(id="d", name="D", provider="p", frequency="A",
                    series=(SeriesDef(id="a", name="A", unit="persons", code="X", scale=10000),))
    conn = _db.connect(":memory:")
    assert update_dataset(conn, ds, provider_factory=lambda n: P()).status == "ok"
    assert _db.get_observations(conn, "d")["value"].tolist() == [1.4e9]
