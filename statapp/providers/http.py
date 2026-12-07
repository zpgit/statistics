"""Shared HTTP client for providers: browser-like headers, timeout, retries."""

from __future__ import annotations

from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from statapp.providers.base import ProviderError

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}


class _Retryable(Exception):
    pass


def make_client(timeout: float = 30.0, **kwargs: Any) -> httpx.Client:
    return httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True, **kwargs)


@retry(
    retry=retry_if_exception_type(_Retryable),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def _get(client: httpx.Client, url: str, params: dict[str, Any] | None) -> httpx.Response:
    try:
        r = client.get(url, params=params)
    except httpx.TransportError as e:
        raise _Retryable(str(e)) from e
    if r.status_code in (429, 500, 502, 503, 504):
        raise _Retryable(f"HTTP {r.status_code}")
    return r


def get_json(client: httpx.Client, url: str, params: dict[str, Any] | None = None) -> Any:
    """GET and decode JSON; retries transient failures, raises ProviderError otherwise."""
    try:
        r = _get(client, url, params)
    except _Retryable as e:
        raise ProviderError(f"GET {url} failed after retries: {e}") from e
    if r.status_code != 200:
        raise ProviderError(f"GET {r.url} -> HTTP {r.status_code}: {r.text[:200]}")
    try:
        return r.json()
    except ValueError as e:
        raise ProviderError(f"GET {r.url} returned non-JSON: {r.text[:200]}") from e


@retry(
    retry=retry_if_exception_type(_Retryable),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def _post(client: httpx.Client, url: str, json_body: Any, headers: dict[str, str] | None) -> httpx.Response:
    try:
        r = client.post(url, json=json_body, headers=headers)
    except httpx.TransportError as e:
        raise _Retryable(str(e)) from e
    if r.status_code in (429, 500, 502, 503, 504):
        raise _Retryable(f"HTTP {r.status_code}")
    return r


def post_json(
    client: httpx.Client, url: str, json_body: Any, headers: dict[str, str] | None = None
) -> Any:
    """POST a JSON body and decode the JSON reply; same retry/error handling as get_json."""
    try:
        r = _post(client, url, json_body, headers)
    except _Retryable as e:
        raise ProviderError(f"POST {url} failed after retries: {e}") from e
    if r.status_code != 200:
        raise ProviderError(f"POST {r.url} -> HTTP {r.status_code}: {r.text[:200]}")
    try:
        return r.json()
    except ValueError as e:
        raise ProviderError(f"POST {r.url} returned non-JSON: {r.text[:200]}") from e
