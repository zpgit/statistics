"""Catalog browser: python -m statapp.providers.nbs {tree|indicators} ..."""

from __future__ import annotations

import argparse
import sys
from typing import Any

import httpx

from statapp.providers.base import ProviderError
from statapp.providers.http import get_json, make_client
from statapp.providers.nbs import BASE_URL, REFERER, TREES


def tree_nodes(client: httpx.Client, pid: str | None, freq: str) -> list[dict[str, Any]]:
    code, root = TREES[freq]
    payload = get_json(client, BASE_URL + "new/queryIndexTreeAsync", {"pid": pid or root, "code": code})
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ProviderError(f"nbs: unexpected tree response: {str(payload)[:200]}")
    return payload["data"]


def indicator_list(client: httpx.Client, cid: str) -> list[dict[str, Any]]:
    payload = get_json(client, BASE_URL + "new/queryIndicatorsByCid", {"cid": cid, "dt": "", "name": ""})
    try:
        return payload["data"]["list"]
    except (KeyError, TypeError):
        raise ProviderError(f"nbs: unexpected indicators response: {str(payload)[:200]}") from None


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m statapp.providers.nbs", description="Browse the NBS catalog.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tree", help="list child catalogs (default: the root of --freq)")
    t.add_argument("pid", nargs="?", default=None)
    t.add_argument("--freq", choices=list(TREES), default="A")
    i = sub.add_parser("indicators", help="list indicators of a leaf catalog")
    i.add_argument("cid")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    client = make_client(timeout=60.0)
    client.headers["Referer"] = REFERER
    if a.cmd == "tree":
        for n in tree_nodes(client, a.pid, a.freq):
            print(f"{n['_id']}  {'leaf' if n.get('isLeaf') else 'node'}  {str(n.get('name', '')).strip()}")
    else:
        for n in indicator_list(client, a.cid):
            print(f"{a.cid}/{n['_id']}  {str(n.get('i_showname', '')).strip()}  [{n.get('du_name', '')}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
