"""Static-site export: JSON/CSV data files, optional db copy, and frontend assets."""

from __future__ import annotations

import csv
import html
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from statapp import db

DATA_FORMAT_VERSION = 1
WEB_DIR = Path(__file__).parent / "web"  # static frontend source (may not exist yet)


def _columns(conn, dataset_id: str) -> tuple[list[dict], list[str], dict[str, dict[str, float]]]:
    """Series defs (definition order), sorted period union, and {sid: {period: value}}."""
    series = db.list_series(conn, dataset_id)
    df = db.get_observations(conn, dataset_id)
    values: dict[str, dict[str, float]] = {s["id"]: {} for s in series}
    for sid, period, v in df.itertuples(index=False, name=None):
        values[sid][period] = round(float(v), 10)
    periods = sorted({p for m in values.values() for p in m})
    return series, periods, values


def export_dataset(conn, dataset_id: str) -> dict:
    """Columnar per-dataset document: periods plus null-padded value arrays."""
    ds = next((d for d in db.list_datasets(conn) if d["id"] == dataset_id), None)
    if ds is None:
        raise KeyError(f"unknown dataset: {dataset_id}")
    series, periods, values = _columns(conn, dataset_id)
    return {
        "version": DATA_FORMAT_VERSION,
        "id": dataset_id,
        "frequency": ds["frequency"],
        "periods": periods,
        "series": {s["id"]: [values[s["id"]].get(p) for p in periods] for s in series},
    }


def build_catalog(conn, generated_at: str | None = None) -> dict:
    generated_at = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    datasets = []
    for ds in db.list_datasets(conn):
        series, _, values = _columns(conn, ds["id"])
        datasets.append({
            **{k: ds.get(k) for k in ("id", "name", "name_zh", "description", "frequency",
                                      "source", "source_url", "last_updated")},
            "latest_period": db.latest_period(conn, ds["id"]),
            "file": f"data/{ds['id']}.json",
            "csv": f"data/{ds['id']}.csv",
            "series": [{
                "id": s["id"], "name": s["name"], "name_zh": s["name_zh"], "unit": s["unit"],
                "description": s["description"], "derived": bool(s["derived"]),
                "first": min(values[s["id"]], default=None),
                "last": max(values[s["id"]], default=None),
                "count": len(values[s["id"]]),
            } for s in series],
        })
    return {"version": DATA_FORMAT_VERSION, "generated_at": generated_at, "datasets": datasets}


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _write_csv(path: Path, doc: dict) -> None:
    ids = list(doc["series"])
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["period", *ids])
        for i, p in enumerate(doc["periods"]):
            w.writerow([p, *("" if doc["series"][s][i] is None else repr(doc["series"][s][i]) for s in ids)])


def _placeholder_index(catalog: dict) -> str:
    items = "\n".join(
        f'<li><a href="{html.escape(d["file"])}">{html.escape(d["name"])}</a>'
        f' ({html.escape(d["name_zh"] or "")}) &mdash; <a href="{html.escape(d["csv"])}">CSV</a>'
        f' &mdash; latest period: {html.escape(str(d["latest_period"] or "none"))}</li>'
        for d in catalog["datasets"])
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            "<title>Public statistics</title></head><body>\n<h1>Public statistics</h1>\n"
            f"<h2>Datasets</h2>\n<ul>\n{items}\n</ul>\n"
            f'<p>Generated at {html.escape(catalog["generated_at"])}. '
            '<a href="data/catalog.json">Catalog (JSON)</a></p>\n</body></html>\n')


def _check_clean_target(out: Path) -> None:
    resolved = out.resolve()
    if resolved == resolved.parent:
        raise ValueError(f"refusing to clean filesystem root: {out}")
    if resolved == Path.home().resolve():
        raise ValueError(f"refusing to clean home directory: {out}")
    if resolved == Path.cwd().resolve():
        raise ValueError(f"refusing to clean current working directory: {out}")
    if resolved.is_file():
        raise ValueError(f"output path is a file: {out}")
    if resolved.is_dir() and any(resolved.iterdir()) and not (
            (resolved / "data" / "catalog.json").exists() or (resolved / ".nojekyll").exists()):
        raise ValueError(f"refusing to clean non-empty directory that is not a previous build: {out}")


def build_site(conn, out_dir: Path, *, db_path: Path | None = None, clean: bool = True) -> dict:
    out = Path(out_dir)
    if clean:
        _check_clean_target(out)
        if out.is_dir():
            for child in out.iterdir():
                shutil.rmtree(child) if child.is_dir() else child.unlink()
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    catalog = build_catalog(conn)
    for d in catalog["datasets"]:
        doc = export_dataset(conn, d["id"])
        _write_json(data / f"{d['id']}.json", doc)
        _write_csv(data / f"{d['id']}.csv", doc)
    _write_json(data / "catalog.json", catalog)
    if db_path is not None:
        src, dst = sqlite3.connect(str(db_path)), sqlite3.connect(str(data / "stats.db"))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    if WEB_DIR.is_dir():
        shutil.copytree(WEB_DIR, out, dirs_exist_ok=True)
    else:
        (out / "index.html").write_text(_placeholder_index(catalog), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return catalog
