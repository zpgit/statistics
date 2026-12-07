"""Dataset updater: fetch from providers (with fallback), store, recompute derived series."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import httpx
import pandas as pd

from statapp import db
from statapp.derive import compute_derived
from statapp.models import OBS_COLUMNS, DatasetDef
from statapp.periods import shift_period, validate_period
from statapp.providers import Provider, ProviderError, get_provider

DEFAULT_OVERLAP = {"M": 12, "Q": 4, "A": 3}  # periods re-fetched to catch revisions
_FETCH_ERRORS = (ProviderError, httpx.HTTPError, OSError, ValueError)


@dataclass(frozen=True)
class UpdateResult:
    dataset_id: str
    status: str  # "ok" | "failed"
    provider: str | None  # provider that supplied data (primary or fallback name); None if failed
    rows: int  # observations written (fetched + derived)
    latest_period: str | None
    used_fallback: bool
    message: str | None  # error text on failure; note on fallback use


def _validate(ds: DatasetDef, df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or list(df.columns) != OBS_COLUMNS:
        raise ValueError(f"provider returned unexpected columns (expected {OBS_COLUMNS})")
    unknown = sorted(set(df["series_id"]) - {s.id for s in ds.fetched_series()})
    if unknown:
        raise ValueError(f"provider returned unknown series: {unknown}")
    for p in df["period"].unique():
        validate_period(p, ds.frequency)
    return df


def _fetch(ds: DatasetDef, factory: Callable[[str], Provider], since: str | None):
    """Return (provider_name, frame, fallback_note); raise the last error if all sources fail."""
    try:
        df = _validate(ds, factory(ds.provider).fetch(ds.codes(), ds.frequency, ds.params, since)).copy()
        scales = {s.id: s.scale for s in ds.fetched_series()}
        df["value"] = df["value"] * df["series_id"].map(scales)
        return ds.provider, df, None
    except _FETCH_ERRORS as primary_err:
        fb = ds.fallback
        if fb is None:
            raise
        note = f"primary provider '{ds.provider}' failed ({primary_err}); used fallback '{fb.provider}'"
        try:
            df = factory(fb.provider).fetch(fb.codes, ds.frequency, fb.params, since)
            df = _validate(ds, df).copy()
            df["value"] = df["value"] * df["series_id"].map(lambda s: fb.scales.get(s, 1.0))
        except _FETCH_ERRORS as fb_err:
            # ProviderError, not type(fb_err): e.g. httpx.HTTPStatusError needs extra ctor args.
            raise ProviderError(f"{primary_err}; fallback '{fb.provider}' failed: {fb_err}") from fb_err
        return fb.provider, df, note


def update_dataset(
    conn,
    ds: DatasetDef,
    *,
    full: bool = False,
    overlap: int | None = None,
    provider_factory: Callable[[str], Provider] = get_provider,
) -> UpdateResult:
    db.upsert_dataset(conn, ds)
    fetched_ids = [s.id for s in ds.fetched_series()]
    since = None
    if not full:
        latest = max(
            (p for p in (db.latest_period(conn, ds.id, sid) for sid in fetched_ids) if p), default=None
        )
        if latest is not None:
            n = DEFAULT_OVERLAP[ds.frequency] if overlap is None else overlap
            since = shift_period(latest, -n)
    log_id = db.start_update(conn, ds.id, provider=ds.provider)
    try:
        provider, df, note = _fetch(ds, provider_factory, since)
        with db.transaction(conn):
            rows = db.upsert_observations(conn, ds.id, df, provider=provider)
            history = db.get_observations(conn, ds.id, fetched_ids)
            derived = compute_derived(ds, history)
            rows += db.upsert_observations(conn, ds.id, derived, provider="derived")
    except _FETCH_ERRORS as e:
        msg = str(e) or type(e).__name__
        db.finish_update(conn, log_id, "failed", message=msg)
        return UpdateResult(ds.id, "failed", None, 0, db.latest_period(conn, ds.id), False, msg)
    db.finish_update(conn, log_id, "ok", rows_upserted=rows, message=note)
    return UpdateResult(ds.id, "ok", provider, rows, db.latest_period(conn, ds.id), note is not None, note)


def update_all(
    conn,
    datasets: Mapping[str, DatasetDef],
    *,
    only: Sequence[str] | None = None,
    full: bool = False,
    provider_factory: Callable[[str], Provider] = get_provider,
) -> list[UpdateResult]:
    if only is not None:
        unknown = sorted(set(only) - set(datasets))
        if unknown:
            raise ValueError(f"unknown dataset(s) {unknown}; available: {sorted(datasets)}")
    ids = sorted(datasets) if only is None else sorted(set(only))
    return [
        update_dataset(conn, datasets[i], full=full, provider_factory=provider_factory) for i in ids
    ]
