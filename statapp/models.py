"""Core data definitions shared by every layer (providers, db, loader, site).

Period string formats (canonical, used everywhere incl. the db):
    "M" monthly    -> "YYYY-MM"   e.g. "2026-10"
    "Q" quarterly  -> "YYYY-Qn"   e.g. "2026-Q3"
    "A" annual     -> "YYYY"      e.g. "2025"
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Frequency = Literal["M", "Q", "A"]
FREQUENCIES: tuple[str, ...] = ("M", "Q", "A")

# Columns of every observation DataFrame passed between layers.
OBS_COLUMNS: list[str] = ["series_id", "period", "value"]


@dataclass(frozen=True)
class SeriesDef:
    """One indicator inside a dataset.

    Exactly one of `code` (fetched from the provider) or `derived`
    (expression over other series of the same dataset) must be set.
    """

    id: str
    name: str
    unit: str
    code: str | None = None
    derived: str | None = None
    name_zh: str | None = None
    description: str | None = None
    scale: float = 1.0  # multiplier applied to fetched values (e.g. 10k persons -> persons = 10000)

    @property
    def is_derived(self) -> bool:
        return self.derived is not None


@dataclass(frozen=True)
class FallbackDef:
    """Alternative provider used when the primary fetch fails.

    `codes` maps series_id -> provider code for the series it can supply.
    `scales` maps series_id -> multiplier applied to fallback values so they
    match the primary series unit (e.g. persons -> 10k persons = 0.0001).
    """

    provider: str
    codes: dict[str, str]
    params: dict[str, Any] = field(default_factory=dict)
    scales: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class DatasetDef:
    id: str
    name: str
    provider: str
    frequency: Frequency
    series: tuple[SeriesDef, ...]
    name_zh: str | None = None
    description: str | None = None
    source: str | None = None          # human-readable attribution, e.g. "National Bureau of Statistics of China"
    source_url: str | None = None
    params: dict[str, Any] = field(default_factory=dict)  # provider-specific, e.g. {"dbcode": "hgyd"}
    fallback: FallbackDef | None = None

    def fetched_series(self) -> tuple[SeriesDef, ...]:
        return tuple(s for s in self.series if not s.is_derived)

    def derived_series(self) -> tuple[SeriesDef, ...]:
        return tuple(s for s in self.series if s.is_derived)

    def codes(self) -> dict[str, str]:
        """series_id -> provider code for the primary provider."""
        return {s.id: s.code for s in self.fetched_series() if s.code is not None}
