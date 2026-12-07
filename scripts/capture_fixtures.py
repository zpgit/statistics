"""Capture real provider responses into tests/fixtures/<provider>/.

Usage: python scripts/capture_fixtures.py {worldbank,eastmoney,all}
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def capture_worldbank() -> None:
    out = FIXTURES / "worldbank"
    out.mkdir(parents=True, exist_ok=True)
    base = "https://api.worldbank.org/v2/country/CHN/indicator/"
    cases = {
        "SP.POP.TOTL": "pop_total.json",
        "SP.DYN.CBRT.IN": "birth_rate.json",
        "XX.NOT.REAL": "error_invalid_indicator.json",
    }
    for code, fname in cases.items():
        r = httpx.get(base + code, params={"format": "json", "per_page": 5}, timeout=30)
        (out / fname).write_text(r.text, encoding="utf-8")
        print(f"worldbank {code}: HTTP {r.status_code} -> {out / fname}")


def capture_eastmoney() -> None:
    out = FIXTURES / "eastmoney"
    out.mkdir(parents=True, exist_ok=True)
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    base = {
        "reportName": "RPT_ECONOMY_CPI",
        "columns": "REPORT_DATE,NATIONAL_SAME,NATIONAL_SEQUENTIAL",
        "sortColumns": "REPORT_DATE",
        "sortTypes": -1,
        "pageSize": 3,
    }
    cases = {
        "cpi_page1.json": {**base, "pageNumber": 1},
        "cpi_page2.json": {**base, "pageNumber": 2},
        "cpi_since.json": {**base, "pageNumber": 1, "filter": "(REPORT_DATE>='2026-01-01')"},
        "error_invalid_report.json": {**base, "reportName": "RPT_NOPE", "pageNumber": 1},
    }
    for fname, params in cases.items():
        r = httpx.get(url, params=params, timeout=30)
        (out / fname).write_text(r.text, encoding="utf-8")
        print(f"eastmoney {fname}: HTTP {r.status_code} -> {out / fname}")


CAPTURES = {"worldbank": capture_worldbank, "eastmoney": capture_eastmoney}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("provider", choices=[*CAPTURES, "all"])
    a = p.parse_args()
    for name, fn in CAPTURES.items():
        if a.provider in (name, "all"):
            fn()


if __name__ == "__main__":
    main()
