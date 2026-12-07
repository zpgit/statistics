"""Helpers for canonical period strings: "YYYY-MM" (M), "YYYY-Qn" (Q), "YYYY" (A)."""

from __future__ import annotations

import re

from statapp.models import FREQUENCIES, Frequency

_RE: dict[str, re.Pattern[str]] = {
    "M": re.compile(r"^(\d{4})-(\d{2})$"),
    "Q": re.compile(r"^(\d{4})-Q(\d)$"),
    "A": re.compile(r"^(\d{4})$"),
}
_LIMITS = {"M": 12, "Q": 4, "A": 1}


def _parse(period: str, freq: str) -> tuple[int, int]:
    """Return (year, sub) where sub is month/quarter (1 for annual)."""
    if freq not in FREQUENCIES:
        raise ValueError(f"unknown frequency {freq!r}")
    m = _RE[freq].match(period) if isinstance(period, str) else None
    if not m:
        raise ValueError(f"invalid {freq} period {period!r}")
    year = int(m.group(1))
    sub = int(m.group(2)) if freq != "A" else 1
    if not 1 <= sub <= _LIMITS[freq]:
        raise ValueError(f"invalid {freq} period {period!r}: out of range")
    return year, sub


def validate_period(period: str, freq: Frequency) -> None:
    _parse(period, freq)


def period_freq(period: str) -> Frequency:
    for freq in ("M", "Q", "A"):
        try:
            _parse(period, freq)
            return freq  # type: ignore[return-value]
        except ValueError:
            pass
    raise ValueError(f"invalid period {period!r}")


def _format(year: int, sub: int, freq: str) -> str:
    return {"M": f"{year:04d}-{sub:02d}", "Q": f"{year:04d}-Q{sub}", "A": f"{year:04d}"}[freq]


def shift_period(period: str, n: int) -> str:
    freq = period_freq(period)
    year, sub = _parse(period, freq)
    per_year = _LIMITS[freq]
    idx = year * per_year + (sub - 1) + n
    return _format(idx // per_year, idx % per_year + 1, freq)


def period_range(start: str, end: str) -> list[str]:
    fs, fe = period_freq(start), period_freq(end)
    if fs != fe:
        raise ValueError(f"frequency mismatch: {start!r} ({fs}) vs {end!r} ({fe})")
    out, p = [], start
    while p <= end:  # canonical strings sort chronologically
        out.append(p)
        p = shift_period(p, 1)
    return out
