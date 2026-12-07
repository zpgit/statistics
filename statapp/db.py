"""SQLite storage layer.

Series ids: the ``series.id`` column holds the *qualified* id
``"{dataset_id}.{series_id}"`` so it is globally unique. Every public function
takes and returns the *short* series id (as used in DatasetDef and in
observation DataFrames) together with a dataset_id, and translates internally.

Commit rule: every writing function (``upsert_dataset``, ``upsert_observations``,
``start_update``, ``finish_update``) runs atomically and commits itself when no
transaction is open on entry. Inside ``transaction(conn)`` (or any open
transaction) they never commit; the outermost ``transaction`` does. The
connection runs in autocommit mode (``isolation_level=None``) so BEGIN/COMMIT
are fully explicit.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import pandas as pd

from statapp.models import OBS_COLUMNS, DatasetDef

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS dataset(
    id TEXT PRIMARY KEY, name TEXT NOT NULL, name_zh TEXT, description TEXT,
    provider TEXT NOT NULL,
    frequency TEXT NOT NULL CHECK(frequency IN ('M','Q','A')),
    source TEXT, source_url TEXT, last_updated TEXT);
CREATE TABLE IF NOT EXISTS series(
    id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES dataset(id) ON DELETE CASCADE,
    name TEXT NOT NULL, name_zh TEXT, unit TEXT NOT NULL, code TEXT,
    derived TEXT, description TEXT);
CREATE TABLE IF NOT EXISTS observation(
    series_id TEXT NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    period TEXT NOT NULL, value REAL NOT NULL, provider TEXT,
    fetched_at TEXT NOT NULL, PRIMARY KEY(series_id, period));
CREATE TABLE IF NOT EXISTS update_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT, dataset_id TEXT NOT NULL,
    started_at TEXT NOT NULL, finished_at TEXT,
    status TEXT NOT NULL CHECK(status IN ('running','ok','failed')),
    provider TEXT, rows_upserted INTEGER DEFAULT 0, message TEXT);
CREATE INDEX IF NOT EXISTS idx_series_dataset ON series(dataset_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _qid(dataset_id: str, series_id: str) -> str:
    return f"{dataset_id}.{series_id}"


def connect(path: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) the database and ensure the schema exists."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create tables if missing (idempotent) and stamp the schema version."""
    conn.execute("PRAGMA foreign_keys=ON")
    with _atomic(conn):
        for stmt in _SCHEMA.split(";"):
            if stmt.strip():
                conn.execute(stmt)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


@contextmanager
def _atomic(conn: sqlite3.Connection) -> Iterator[None]:
    """Join an open transaction, or run a private one (commit/rollback)."""
    if conn.in_transaction:
        yield
        return
    conn.execute("BEGIN")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """BEGIN/COMMIT block; ROLLBACK and re-raise on exception. Joins an open one."""
    with _atomic(conn):
        yield conn


def upsert_dataset(conn: sqlite3.Connection, ds: DatasetDef) -> None:
    """Insert/update the dataset and its series; drop series no longer defined."""
    with _atomic(conn):
        conn.execute(
            """INSERT INTO dataset(id, name, name_zh, description, provider, frequency, source, source_url)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, name_zh=excluded.name_zh,
                 description=excluded.description, provider=excluded.provider,
                 frequency=excluded.frequency, source=excluded.source,
                 source_url=excluded.source_url""",
            (ds.id, ds.name, ds.name_zh, ds.description, ds.provider, ds.frequency,
             ds.source, ds.source_url),
        )
        rows = [
            (_qid(ds.id, s.id), ds.id, s.name, s.name_zh, s.unit, s.code, s.derived, s.description)
            for s in ds.series
        ]
        conn.executemany(
            """INSERT INTO series(id, dataset_id, name, name_zh, unit, code, derived, description)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, name_zh=excluded.name_zh,
                 unit=excluded.unit, code=excluded.code, derived=excluded.derived,
                 description=excluded.description""",
            rows,
        )
        keep = {r[0] for r in rows}
        for (qid,) in conn.execute("SELECT id FROM series WHERE dataset_id=?", (ds.id,)).fetchall():
            if qid not in keep:
                conn.execute("DELETE FROM series WHERE id=?", (qid,))


def upsert_observations(
    conn: sqlite3.Connection, dataset_id: str, df: pd.DataFrame, provider: str | None = None
) -> int:
    """Upsert observations (short series ids). Returns the number of rows written.

    NaN values are dropped; unknown series ids raise ValueError.
    """
    missing = [c for c in OBS_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"observation DataFrame missing columns: {missing}")
    df = df[OBS_COLUMNS].dropna(subset=["value"])
    known = {r["short_id"] for r in _series_rows(conn, dataset_id)}
    unknown = sorted(set(df["series_id"]) - known)
    if unknown:
        raise ValueError(f"unknown series for dataset '{dataset_id}': {unknown}")
    now = _now()
    rows = [
        (_qid(dataset_id, str(s)), str(p), float(v), provider, now)
        for s, p, v in df.itertuples(index=False, name=None)
    ]
    with _atomic(conn):
        conn.executemany(
            """INSERT INTO observation(series_id, period, value, provider, fetched_at)
               VALUES(?,?,?,?,?)
               ON CONFLICT(series_id, period) DO UPDATE SET value=excluded.value,
                 provider=excluded.provider, fetched_at=excluded.fetched_at""",
            rows,
        )
    return len(rows)


def _series_rows(conn: sqlite3.Connection, dataset_id: str) -> list[sqlite3.Row]:
    prefix_len = len(dataset_id) + 2  # 1-based substr start after "<dataset_id>."
    return conn.execute(
        "SELECT *, substr(id, ?) AS short_id FROM series WHERE dataset_id=? ORDER BY rowid",
        (prefix_len, dataset_id),
    ).fetchall()


def latest_period(
    conn: sqlite3.Connection, dataset_id: str, series_id: str | None = None
) -> str | None:
    """Max period for the dataset (or one series); None if there is no data."""
    if series_id is not None:
        sql, args = "SELECT MAX(period) FROM observation WHERE series_id=?", (_qid(dataset_id, series_id),)
    else:
        sql = ("SELECT MAX(o.period) FROM observation o JOIN series s ON s.id=o.series_id "
               "WHERE s.dataset_id=?")
        args = (dataset_id,)
    return conn.execute(sql, args).fetchone()[0]


def get_observations(
    conn: sqlite3.Connection,
    dataset_id: str,
    series_ids: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> pd.DataFrame:
    """Observations as OBS_COLUMNS (short ids), sorted, with inclusive bounds."""
    prefix_len = len(dataset_id) + 2
    sql = ("SELECT substr(o.series_id, ?) AS series_id, o.period, o.value "
           "FROM observation o JOIN series s ON s.id=o.series_id WHERE s.dataset_id=?")
    args: list = [prefix_len, dataset_id]
    if series_ids is not None:
        sql += f" AND o.series_id IN ({','.join('?' * len(series_ids))})"
        args += [_qid(dataset_id, s) for s in series_ids]
    if start is not None:
        sql += " AND o.period>=?"
        args.append(start)
    if end is not None:
        sql += " AND o.period<=?"
        args.append(end)
    sql += " ORDER BY series_id, o.period"
    rows = conn.execute(sql, args).fetchall()
    return pd.DataFrame([tuple(r) for r in rows], columns=OBS_COLUMNS)


def list_datasets(conn: sqlite3.Connection) -> list[dict]:
    """All datasets as dicts, ordered by id."""
    return [dict(r) for r in conn.execute("SELECT * FROM dataset ORDER BY id")]


def list_series(conn: sqlite3.Connection, dataset_id: str) -> list[dict]:
    """Series of a dataset as dicts with short ids, in definition order."""
    out = []
    for r in _series_rows(conn, dataset_id):
        d = dict(r)
        d["id"] = d.pop("short_id")
        out.append(d)
    return out


def start_update(conn: sqlite3.Connection, dataset_id: str, provider: str | None = None) -> int:
    """Open an update_log row with status 'running'; returns its id."""
    with _atomic(conn):
        cur = conn.execute(
            "INSERT INTO update_log(dataset_id, started_at, status, provider) "
            "VALUES(?,?, 'running', ?)",
            (dataset_id, _now(), provider),
        )
    return int(cur.lastrowid)


def finish_update(
    conn: sqlite3.Connection,
    log_id: int,
    status: str,
    rows_upserted: int = 0,
    message: str | None = None,
) -> None:
    """Close a log row; on 'ok' also set dataset.last_updated."""
    if status not in ("ok", "failed"):
        raise ValueError(f"status must be 'ok' or 'failed', got {status!r}")
    finished = _now()
    with _atomic(conn):
        row = conn.execute("SELECT dataset_id FROM update_log WHERE id=?", (log_id,)).fetchone()
        if row is None:
            raise ValueError(f"unknown update_log id {log_id}")
        conn.execute(
            "UPDATE update_log SET finished_at=?, status=?, rows_upserted=?, message=? WHERE id=?",
            (finished, status, rows_upserted, message, log_id),
        )
        if status == "ok":
            conn.execute("UPDATE dataset SET last_updated=? WHERE id=?", (finished, row["dataset_id"]))
