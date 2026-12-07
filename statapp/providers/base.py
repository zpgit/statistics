"""Provider contract: one client per data provider (NBS, World Bank, ...).

A provider knows *how* to talk to a remote service. *What* to fetch comes
from a DatasetDef (YAML). Providers must return a DataFrame with exactly
OBS_COLUMNS, periods in the canonical format for the requested frequency
(see statapp.models), float values, and no NaN rows.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any, ClassVar, TypeVar

import pandas as pd

from statapp.models import Frequency


class ProviderError(RuntimeError):
    """Raised when a provider cannot fetch or parse data."""


class Provider(ABC):
    name: ClassVar[str]

    @abstractmethod
    def fetch(
        self,
        codes: Mapping[str, str],
        frequency: Frequency,
        params: Mapping[str, Any],
        since: str | None = None,
    ) -> pd.DataFrame:
        """Fetch observations.

        codes:     series_id -> provider indicator code
        frequency: "M" | "Q" | "A"
        params:    provider-specific options from the dataset YAML
        since:     canonical period; return data for periods >= since
                   (None = full history available)
        returns:   DataFrame[OBS_COLUMNS]
        """


_P = TypeVar("_P", bound=type[Provider])
_REGISTRY: dict[str, type[Provider]] = {}


def register_provider(cls: _P) -> _P:
    name = getattr(cls, "name", None)
    if not name:
        raise TypeError(f"{cls.__name__} must define a non-empty 'name'")
    if name in _REGISTRY and _REGISTRY[name] is not cls:
        raise ValueError(f"provider '{name}' already registered")
    _REGISTRY[name] = cls
    return cls


def get_provider(name: str, **kwargs: Any) -> Provider:
    try:
        cls = _REGISTRY[name]
    except KeyError:
        raise ProviderError(
            f"unknown provider '{name}'; available: {sorted(_REGISTRY)}"
        ) from None
    return cls(**kwargs)


def available_providers() -> list[str]:
    return sorted(_REGISTRY)
