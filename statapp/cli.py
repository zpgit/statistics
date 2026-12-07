"""``stats`` command-line interface."""

from __future__ import annotations

import csv
import functools
import io
import json
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

import typer

from statapp import db, loader, sitebuild, updater
from statapp.providers import get_provider

# Tests monkeypatch this to avoid network access.
PROVIDER_FACTORY = get_provider

DEFAULT_DB = "data/stats.db"

app = typer.Typer(help="Collect and publish public statistics.", no_args_is_help=True,
                  add_completion=False)


def fail(message: str, code: int = 2) -> "typer.Exit":
    typer.echo(f"Error: {message}", err=True)
    return typer.Exit(code)


def _fix_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


@app.callback()
def main(
    ctx: typer.Context,
    db_path: Path = typer.Option(
        Path(DEFAULT_DB), "--db", envvar="STATS_DB", show_default=True,
        help="SQLite database file (env: STATS_DB)."),
    datasets_dir: Path = typer.Option(
        loader.DEFAULT_DATASET_DIR, "--datasets-dir", help="Directory with dataset YAML files."),
) -> None:
    _fix_console()
    ctx.obj = {"db": Path(db_path), "datasets_dir": Path(datasets_dir)}


# ---------------------------------------------------------------- helpers

def _datasets(ctx: typer.Context) -> dict:
    d = ctx.obj["datasets_dir"]
    try:
        return loader.load_datasets(d)
    except FileNotFoundError:
        raise fail(f"datasets directory not found: {d}")
    except (loader.DatasetConfigError, OSError) as e:
        raise fail(f"cannot load datasets: {e}")


def _open_existing(ctx: typer.Context):
    path = ctx.obj["db"]
    if not path.is_file():
        raise fail(f"database not found: {path}. Run 'stats update' first.")
    return db.connect(path)


def _table(headers: list[str], rows: list[list[str]], right: set[int] = frozenset()) -> str:
    widths = [max(len(str(x)) for x in col) for col in zip(headers, *rows)] if rows else [len(h) for h in headers]

    def fmt(r):
        return "  ".join(
            str(c).rjust(w) if i in right else str(c).ljust(w) for i, (c, w) in enumerate(zip(r, widths))
        ).rstrip()

    lines = [fmt(headers), "  ".join("-" * w for w in widths)] + [fmt(r) for r in rows]
    return "\n".join(lines)


def _fmt_value(v) -> str:
    if v is None or v != v:
        return ""
    return f"{v:.10g}" if abs(v) < 1e15 else repr(v)


def _wide(doc: dict) -> tuple[list[str], list[str], dict]:
    return list(doc["series"]), doc["periods"], doc["series"]


def _require_dataset(conn, dataset_id: str) -> None:
    if dataset_id not in {d["id"] for d in db.list_datasets(conn)}:
        raise fail(f"unknown dataset '{dataset_id}' (not in database; run 'stats update' first, "
                   "or check 'stats list')")


# ---------------------------------------------------------------- commands

@app.command("list")
def list_cmd(ctx: typer.Context) -> None:
    """List datasets with their database state."""
    defs = _datasets(ctx)
    state: dict[str, dict] = {}
    counts: dict[str, int] = {}
    latest: dict[str, str | None] = {}
    path = ctx.obj["db"]
    if path.is_file():
        conn = db.connect(path)
        try:
            state = {d["id"]: d for d in db.list_datasets(conn)}
            for i in defs:
                latest[i] = db.latest_period(conn, i)
        finally:
            conn.close()
    rows = []
    for i, ds in sorted(defs.items()):
        rows.append([i, ds.name, ds.frequency, ds.provider, str(len(ds.series)),
                     latest.get(i) or "", (state.get(i) or {}).get("last_updated") or ""])
    typer.echo(_table(["id", "name", "freq", "provider", "series", "latest", "last updated"],
                      rows, right={4}))


@app.command()
def update(
    ctx: typer.Context,
    ids: Optional[list[str]] = typer.Argument(None, help="Dataset ids (default: all)."),
    full: bool = typer.Option(False, "--full", help="Re-fetch the full history."),
) -> None:
    """Fetch new data from providers into the database."""
    defs = _datasets(ctx)
    only = list(ids) if ids else None
    if only:
        unknown = sorted(set(only) - set(defs))
        if unknown:
            raise fail(f"unknown dataset(s): {', '.join(unknown)}; available: {', '.join(sorted(defs))}")
    conn = db.connect(ctx.obj["db"])
    try:
        results = updater.update_all(conn, defs, only=only, full=full, provider_factory=PROVIDER_FACTORY)
    finally:
        conn.close()
    failed = False
    for r in results:
        if r.status != "ok":
            failed = True
        prov = "-" if r.provider is None else r.provider + (" (fallback)" if r.used_fallback else "")
        typer.echo("  ".join([r.dataset_id, r.status.upper(), f"provider={prov}", f"rows={r.rows}",
                              f"latest={r.latest_period or '-'}"]) + (f"  {r.message}" if r.message else ""))
    if failed:
        raise typer.Exit(1)


@app.command()
def show(
    ctx: typer.Context,
    dataset_id: str = typer.Argument(..., metavar="ID"),
    series: Optional[list[str]] = typer.Option(None, "--series", "-s", help="Series to show (repeatable)."),
    last: int = typer.Option(12, "--last", "-n", min=1, help="Number of most recent periods."),
    all_: bool = typer.Option(False, "--all", help="Show all periods."),
) -> None:
    """Print a dataset as a table (periods as rows)."""
    conn = _open_existing(ctx)
    try:
        _require_dataset(conn, dataset_id)
        doc = sitebuild.export_dataset(conn, dataset_id)
    finally:
        conn.close()
    ids, periods, values = _wide(doc)
    if series:
        bad = [s for s in series if s not in ids]
        if bad:
            raise fail(f"unknown series {bad} for '{dataset_id}'; available: {', '.join(ids)}")
        ids = [s for s in ids if s in series]
    idx = list(range(len(periods)))
    if not all_:
        idx = idx[-last:]
    if not idx:
        typer.echo(f"No data for '{dataset_id}' yet. Run 'stats update'.")
        return
    rows = [[periods[i], *(_fmt_value(values[s][i]) for s in ids)] for i in idx]
    typer.echo(_table(["period", *ids], rows, right=set(range(1, len(ids) + 1))))


def _csv_text(doc: dict, newline: str) -> str:
    buf = io.StringIO()
    ids, periods, values = _wide(doc)
    w = csv.writer(buf, lineterminator=newline)
    w.writerow(["period", *ids])
    for i, p in enumerate(periods):
        w.writerow([p, *("" if values[s][i] is None else repr(values[s][i]) for s in ids)])
    return buf.getvalue()


@app.command()
def export(
    ctx: typer.Context,
    dataset_id: str = typer.Argument(..., metavar="ID"),
    fmt: str = typer.Option("csv", "--format", "-f", help="csv or json."),
    output: Optional[Path] = typer.Option(None, "-o", "--output", help="Output file (default: stdout)."),
) -> None:
    """Export a dataset as wide CSV or JSON."""
    fmt = fmt.lower()
    if fmt not in ("csv", "json"):
        raise fail(f"unsupported format '{fmt}' (use csv or json)")
    conn = _open_existing(ctx)
    try:
        _require_dataset(conn, dataset_id)
        doc = sitebuild.export_dataset(conn, dataset_id)
    finally:
        conn.close()
    if output is None:
        text = (_csv_text(doc, "\n") if fmt == "csv"
                else json.dumps(doc, ensure_ascii=False, indent=2))
        typer.echo(text, nl=not text.endswith("\n"))
        return
    try:
        if fmt == "csv":
            with output.open("w", encoding="utf-8-sig", newline="") as f:
                f.write(_csv_text(doc, "\r\n"))
        else:
            output.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except OSError as e:
        raise fail(f"cannot write {output}: {e}", 1)
    typer.echo(f"Wrote {output}", err=True)


def _build(ctx: typer.Context, out: Path, use_db: bool) -> dict:
    defs = _datasets(ctx)
    path = ctx.obj["db"]
    conn = db.connect(path)
    try:
        for ds in defs.values():
            db.upsert_dataset(conn, ds)
        try:
            return sitebuild.build_site(conn, out, db_path=path if use_db else None)
        except ValueError as e:
            raise fail(str(e))
    finally:
        conn.close()


@app.command("build-site")
def build_site_cmd(
    ctx: typer.Context,
    out: Path = typer.Option(Path("site"), "--out", help="Output directory."),
    no_db: bool = typer.Option(False, "--no-db", help="Do not copy the SQLite db into the site."),
) -> None:
    """Build the static site."""
    catalog = _build(ctx, out, not no_db)
    typer.echo(f"Built site in {out} ({len(catalog['datasets'])} datasets)")


class _Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".json": "application/json", ".csv": "text/csv; charset=utf-8"}


def make_server(out: Path, port: int = 8000) -> ThreadingHTTPServer:
    """HTTP server for ``out`` bound to loopback only (port 0 = ephemeral)."""
    handler = functools.partial(_Handler, directory=str(out))
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


@app.command()
def serve(
    ctx: typer.Context,
    out: Path = typer.Option(Path("site"), "--out", help="Site directory."),
    port: int = typer.Option(8000, "--port"),
    build: bool = typer.Option(True, "--build/--no-build", help="Build the site first."),
) -> None:
    """Serve the static site on 127.0.0.1."""
    if build:
        catalog = _build(ctx, out, True)
        typer.echo(f"Built site in {out} ({len(catalog['datasets'])} datasets)")
    elif not Path(out).is_dir():
        raise fail(f"site directory not found: {out}. Run 'stats build-site' or omit --no-build.")
    try:
        server = make_server(out, port)
    except OSError as e:
        raise fail(f"cannot listen on 127.0.0.1:{port}: {e}", 1)
    typer.echo(f"Serving {out} at http://127.0.0.1:{server.server_address[1]}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        typer.echo("\nStopped.")
    finally:
        server.server_close()
