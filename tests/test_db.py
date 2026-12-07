import numpy as np
import pandas as pd
import pytest

from statapp import db
from statapp.models import DatasetDef, SeriesDef


def make_ds(extra: bool = True, unit: str = "index") -> DatasetDef:
    series = [SeriesDef("a", "Alpha", unit, code="A1"), SeriesDef("b", "Beta", "%", derived="a/2")]
    if extra:
        series.append(SeriesDef("c", "Gamma", "%", code="C1"))
    return DatasetDef(id="ds", name="Demo", provider="nbs", frequency="M", series=tuple(series))


def obs(rows):
    return pd.DataFrame(rows, columns=["series_id", "period", "value"])


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "sub" / "t.db")
    db.upsert_dataset(c, make_ds())
    yield c
    c.close()


def test_schema_idempotent(conn):
    db.init_schema(conn)
    db.init_schema(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.connect(":memory:").execute("PRAGMA user_version").fetchone()[0] == 1


def test_upsert_dataset_twice(conn):
    db.upsert_dataset(conn, make_ds(unit="pts"))
    assert len(db.list_datasets(conn)) == 1
    series = db.list_series(conn, "ds")
    assert [s["id"] for s in series] == ["a", "b", "c"]
    assert series[0]["unit"] == "pts" and series[1]["derived"] == "a/2"


def test_series_removal_cascades(conn):
    db.upsert_observations(conn, "ds", obs([("a", "2026-01", 1), ("c", "2026-01", 3)]))
    db.upsert_dataset(conn, make_ds(extra=False))
    assert [s["id"] for s in db.list_series(conn, "ds")] == ["a", "b"]
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 1
    # existing observations are kept on re-upsert
    db.upsert_dataset(conn, make_ds(extra=False))
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 1


def test_upsert_observations_insert_then_update(conn):
    assert db.upsert_observations(conn, "ds", obs([("a", "2026-01", 1.0), ("a", "2026-02", 2.0)]), "nbs") == 2
    assert db.upsert_observations(conn, "ds", obs([("a", "2026-02", 9.0)]), "fallback") == 1
    df = db.get_observations(conn, "ds")
    assert len(df) == 2
    assert df[df.period == "2026-02"].value.iloc[0] == 9.0
    row = conn.execute("SELECT provider, fetched_at FROM observation WHERE period='2026-02'").fetchone()
    assert row["provider"] == "fallback" and row["fetched_at"].endswith("Z")
    assert list(df.columns) == ["series_id", "period", "value"]


def test_nan_dropped(conn):
    n = db.upsert_observations(conn, "ds", obs([("a", "2026-01", np.nan), ("a", "2026-02", 2.0)]))
    assert n == 1
    assert db.get_observations(conn, "ds").period.tolist() == ["2026-02"]


def test_unknown_series_raises(conn):
    with pytest.raises(ValueError, match="zzz"):
        db.upsert_observations(conn, "ds", obs([("a", "2026-01", 1.0), ("zzz", "2026-01", 1.0)]))
    assert db.get_observations(conn, "ds").empty
    with pytest.raises(ValueError):
        db.upsert_observations(conn, "ds", pd.DataFrame({"series_id": ["a"], "period": ["2026-01"]}))


def test_latest_period(conn):
    assert db.latest_period(conn, "ds") is None
    db.upsert_observations(
        conn, "ds", obs([("a", "2026-03", 1), ("a", "2026-01", 1), ("c", "2026-05", 1)])
    )
    assert db.latest_period(conn, "ds") == "2026-05"
    assert db.latest_period(conn, "ds", "a") == "2026-03"
    assert db.latest_period(conn, "ds", "b") is None


def test_get_observations_filters(conn):
    db.upsert_observations(
        conn, "ds",
        obs([("c", "2026-02", 5), ("a", "2026-03", 3), ("a", "2026-01", 1), ("a", "2026-02", 2)]),
    )
    df = db.get_observations(conn, "ds")
    assert list(zip(df.series_id, df.period)) == [
        ("a", "2026-01"), ("a", "2026-02"), ("a", "2026-03"), ("c", "2026-02")]
    assert set(db.get_observations(conn, "ds", ["c"]).series_id) == {"c"}
    df = db.get_observations(conn, "ds", ["a"], start="2026-02", end="2026-03")
    assert df.period.tolist() == ["2026-02", "2026-03"]
    assert db.get_observations(conn, "ds", [], ).empty
    assert db.get_observations(conn, "other").empty


def test_update_log_lifecycle(conn):
    lid = db.start_update(conn, "ds", "nbs")
    row = conn.execute("SELECT * FROM update_log WHERE id=?", (lid,)).fetchone()
    assert row["status"] == "running" and row["finished_at"] is None
    db.finish_update(conn, lid, "failed", message="boom")
    assert db.list_datasets(conn)[0]["last_updated"] is None
    row = conn.execute("SELECT * FROM update_log WHERE id=?", (lid,)).fetchone()
    assert row["status"] == "failed" and row["message"] == "boom" and row["finished_at"]
    lid2 = db.start_update(conn, "ds")
    db.finish_update(conn, lid2, "ok", rows_upserted=7)
    assert db.list_datasets(conn)[0]["last_updated"].endswith("Z")
    assert conn.execute("SELECT rows_upserted FROM update_log WHERE id=?", (lid2,)).fetchone()[0] == 7


def test_commit_rule_outside_transaction(tmp_path):
    path = tmp_path / "c.db"
    c = db.connect(path)
    db.upsert_dataset(c, make_ds())
    db.upsert_observations(c, "ds", obs([("a", "2026-01", 1.0)]))
    assert not c.in_transaction
    other = db.connect(path)  # separate connection sees committed data
    assert len(db.get_observations(other, "ds")) == 1


def test_transaction_commit_and_rollback(conn):
    with db.transaction(conn):
        db.upsert_observations(conn, "ds", obs([("a", "2026-01", 1.0)]))
        assert conn.in_transaction
    assert not conn.in_transaction
    assert len(db.get_observations(conn, "ds")) == 1

    with pytest.raises(RuntimeError):
        with db.transaction(conn):
            db.upsert_observations(conn, "ds", obs([("a", "2026-02", 2.0)]))
            db.upsert_dataset(conn, make_ds(extra=False))
            db.start_update(conn, "ds")
            raise RuntimeError("x")
    assert not conn.in_transaction
    assert db.get_observations(conn, "ds").period.tolist() == ["2026-01"]
    assert len(db.list_series(conn, "ds")) == 3
    assert conn.execute("SELECT COUNT(*) FROM update_log").fetchone()[0] == 0
