"""Load and validate YAML dataset definitions."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from statapp.derive import ExpressionError, parse_expression, referenced_series
from statapp.models import FREQUENCIES, DatasetDef, FallbackDef, SeriesDef

DEFAULT_DATASET_DIR = Path(__file__).parent / "datasets"

_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_TOP_KEYS = {"id", "name", "name_zh", "description", "provider", "frequency", "source",
             "source_url", "params", "series", "fallback"}
_SERIES_KEYS = {"id", "name", "name_zh", "unit", "description", "code", "derived", "scale"}
_FALLBACK_KEYS = {"provider", "params", "series"}


class DatasetConfigError(ValueError):
    """Invalid dataset YAML; message names the file and offending key."""


def _err(path: Path, key: str, msg: str) -> DatasetConfigError:
    return DatasetConfigError(f"{path}: '{key}': {msg}")


def _str(path: Path, d: dict, key: str, where: str, required: bool = False) -> str | None:
    v = d.get(key)
    if v is None:
        if required:
            raise _err(path, where + key, "required key is missing")
        return None
    if not isinstance(v, (str, int, float)) or isinstance(v, bool):
        raise _err(path, where + key, "must be a string")
    return str(v)


def _mapping(path: Path, v: Any, key: str, allowed: set[str]) -> dict:
    if not isinstance(v, dict):
        raise _err(path, key, "must be a mapping")
    for k in v:
        if k not in allowed:
            raise _err(path, f"{key}.{k}" if key else str(k), f"unknown key (allowed: {', '.join(sorted(allowed))})")
    return v


def _check_id(path: Path, value: str, key: str) -> None:
    if not _ID_RE.match(value):
        raise _err(path, key, f"{value!r} must match {_ID_RE.pattern}")


def _parse_series(path: Path, i: int, raw: Any) -> SeriesDef:
    where = f"series[{i}]"
    d = _mapping(path, raw, where, _SERIES_KEYS)
    pre = where + "."
    sid = _str(path, d, "id", pre, True)
    _check_id(path, sid, pre + "id")
    has_code, has_derived = d.get("code") is not None, d.get("derived") is not None
    if has_code == has_derived:
        raise _err(path, pre + "code/derived", f"series '{sid}' needs exactly one of 'code' or 'derived'")
    derived = _str(path, d, "derived", pre)
    if derived is not None:
        try:
            parse_expression(derived)
        except ExpressionError as e:
            raise _err(path, pre + "derived", str(e)) from None
    scale = d.get("scale", 1.0)
    if isinstance(scale, bool) or not isinstance(scale, (int, float)) or scale == 0:
        raise _err(path, pre + "scale", "must be a non-zero number")
    if derived is not None and "scale" in d:
        raise _err(path, pre + "scale", "only fetched series can have a scale")
    return SeriesDef(
        id=sid, name=_str(path, d, "name", pre, True), unit=_str(path, d, "unit", pre, True),
        code=_str(path, d, "code", pre), derived=derived,
        name_zh=_str(path, d, "name_zh", pre), description=_str(path, d, "description", pre),
        scale=float(scale),
    )


def _check_derived_graph(path: Path, series: tuple[SeriesDef, ...]) -> None:
    ids = {s.id for s in series}
    derived_ids = {s.id for s in series if s.derived is not None}
    deps: dict[str, set[str]] = {}
    for s in series:
        if s.derived is None:
            continue
        refs = referenced_series(s.derived)
        unknown = refs - ids
        if unknown:
            raise _err(path, f"series.{s.id}.derived", f"unknown series {sorted(unknown)}")
        deps[s.id] = refs & derived_ids
    state: dict[str, int] = {}

    def visit(n: str, stack: list[str]) -> None:
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            raise _err(path, f"series.{n}.derived", "cycle: " + " -> ".join(stack + [n]))
        state[n] = 1
        for m in sorted(deps[n]):
            visit(m, stack + [n])
        state[n] = 2

    for n in deps:
        visit(n, [])


def _parse_fallback(path: Path, raw: Any, series: tuple[SeriesDef, ...]) -> FallbackDef:
    d = _mapping(path, raw, "fallback", _FALLBACK_KEYS)
    provider = _str(path, d, "provider", "fallback.", True)
    params = d.get("params", {}) or {}
    if not isinstance(params, dict):
        raise _err(path, "fallback.params", "must be a mapping")
    items = d.get("series")
    if not isinstance(items, list) or not items:
        raise _err(path, "fallback.series", "must be a non-empty list")
    by_id = {s.id: s for s in series}
    codes: dict[str, str] = {}
    scales: dict[str, float] = {}
    for i, it in enumerate(items):
        where = f"fallback.series[{i}]"
        it = _mapping(path, it, where, {"id", "code", "scale"})
        if "scale" in it:
            scale = it["scale"]
            if isinstance(scale, bool) or not isinstance(scale, (int, float)) or scale == 0:
                raise _err(path, where + ".scale", "must be a non-zero number")
            scales[it["id"]] = float(scale)
        sid, code = _str(path, it, "id", where + ".", True), _str(path, it, "code", where + ".", True)
        if sid not in by_id:
            raise _err(path, where + ".id", f"unknown series '{sid}'")
        if by_id[sid].is_derived:
            raise _err(path, where + ".id", f"series '{sid}' is derived and cannot have a fallback code")
        if sid in codes:
            raise _err(path, where + ".id", f"duplicate fallback series '{sid}'")
        codes[sid] = code
    return FallbackDef(provider=provider, codes=codes, params=params, scales=scales)


def load_dataset(path: Path) -> DatasetDef:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise DatasetConfigError(f"{path}: invalid YAML: {e}") from None
    if not isinstance(raw, dict):
        raise DatasetConfigError(f"{path}: top level must be a mapping")
    d = _mapping(path, raw, "", _TOP_KEYS)
    did = _str(path, d, "id", "", True)
    _check_id(path, did, "id")
    freq = _str(path, d, "frequency", "", True)
    if freq not in FREQUENCIES:
        raise _err(path, "frequency", f"{freq!r} not in {list(FREQUENCIES)}")
    params = d.get("params", {}) or {}
    if not isinstance(params, dict):
        raise _err(path, "params", "must be a mapping")
    raw_series = d.get("series")
    if not isinstance(raw_series, list) or not raw_series:
        raise _err(path, "series", "required, must be a non-empty list")
    series = tuple(_parse_series(path, i, s) for i, s in enumerate(raw_series))
    seen: set[str] = set()
    for i, s in enumerate(series):
        if s.id in seen:
            raise _err(path, f"series[{i}].id", f"duplicate series id '{s.id}'")
        seen.add(s.id)
    _check_derived_graph(path, series)
    fallback = _parse_fallback(path, d["fallback"], series) if d.get("fallback") is not None else None
    return DatasetDef(
        id=did, name=_str(path, d, "name", "", True), provider=_str(path, d, "provider", "", True),
        frequency=freq, series=series, name_zh=_str(path, d, "name_zh", ""),
        description=_str(path, d, "description", ""), source=_str(path, d, "source", ""),
        source_url=_str(path, d, "source_url", ""), params=params, fallback=fallback,
    )


def load_datasets(directory: Path | None = None) -> dict[str, DatasetDef]:
    directory = Path(directory) if directory is not None else DEFAULT_DATASET_DIR
    files = sorted(p for p in directory.iterdir() if p.suffix in (".yaml", ".yml"))
    out: dict[str, DatasetDef] = {}
    origin: dict[str, Path] = {}
    for f in files:
        ds = load_dataset(f)
        if ds.id in out:
            raise DatasetConfigError(f"{f}: 'id': duplicate dataset id '{ds.id}' (also in {origin[ds.id]})")
        out[ds.id], origin[ds.id] = ds, f
    return out
