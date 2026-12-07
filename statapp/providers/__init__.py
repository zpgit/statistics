from statapp.providers.base import (
    Provider,
    ProviderError,
    available_providers,
    get_provider,
    register_provider,
)

# Import built-in providers so they self-register.
from statapp.providers import eastmoney, eastmoney_kline, nbs, tencent_kline, worldbank  # noqa: E402,F401

__all__ = [
    "Provider",
    "ProviderError",
    "available_providers",
    "get_provider",
    "register_provider",
]
