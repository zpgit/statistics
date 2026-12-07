"""Capture real provider responses into tests/fixtures/<provider>/.

Usage: python scripts/capture_fixtures.py {worldbank,eastmoney,eastmoney_kline,tencent_kline,nbs,all}
"""

from __future__ import annotations

import argparse
import time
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


def capture_eastmoney_kline() -> None:
    out = FIXTURES / "eastmoney_kline"
    out.mkdir(parents=True, exist_ok=True)
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    base = {
        "secid": "1.000001",
        "fields1": "f1,f2,f3",
        "fields2": ",".join(f"f{i}" for i in range(51, 62)),
        "klt": 103,
        "fqt": 0,
        "beg": 20260101,
        "end": "20500101",
    }
    cases = {
        "sse_monthly.json": base,
        "sse_quarterly.json": {**base, "klt": 104, "beg": 20250101},
        "sse_annual.json": {**base, "klt": 106, "beg": 20230101},
        "error_invalid_secid.json": {**base, "secid": "1.999999"},
    }
    from statapp.providers.http import make_client

    client = make_client()  # this host drops requests without a browser-like User-Agent
    for fname, params in cases.items():
        r = client.get(url, params=params)
        (out / fname).write_text(r.text, encoding="utf-8")
        print(f"eastmoney_kline {fname}: HTTP {r.status_code} -> {out / fname}")


def capture_tencent_kline() -> None:
    out = FIXTURES / "tencent_kline"
    out.mkdir(parents=True, exist_ok=True)
    url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
    cases = {
        "sse_monthly.json": "sh000001,month,,,6,",
        "sse_since.json": "sh000001,month,2026-09-01,,100,",
        "stock_qfq.json": "sh600000,month,,,3,qfq",
        "error_invalid_symbol.json": "sh999999,month,,,6,",
        "error_quarter.json": "sh000001,quarter,,,3,",
    }
    from statapp.providers.http import make_client

    client = make_client()
    for fname, param in cases.items():
        r = client.get(url, params={"param": param})
        (out / fname).write_text(r.text, encoding="utf-8")
        print(f"tencent_kline {fname}: HTTP {r.status_code} -> {out / fname}")


def capture_nbs() -> None:
    out = FIXTURES / "nbs"
    out.mkdir(parents=True, exist_ok=True)
    base = "https://data.stats.gov.cn/dg/website/publicrelease/web/external/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://data.stats.gov.cn/dg/website/page.html",
    }
    # The portal's WAF answers the first request with a 302/307 that sets a cookie; follow it.
    client = httpx.Client(headers=headers, timeout=60, follow_redirects=True)
    annual, monthly, quarterly = (
        "884c062607104a91967b22742537f44f",
        "fc982599aa684be7969d7b90b1bd0e84",
        "a94b8b7365a94874968cabbe392cf679",
    )
    rates, pop = "ffed4267bba24830beea5991d4c9bcfc", "6331ad868e8b4f55b8e9b6e765609ce1"
    cpi, gdp = "809d2522b0fe4be89142650341b19083", "28d936104e304aa191e338eb82b6dc09"

    def body(cid, ids, dts, root):
        return {
            "cid": cid, "indicatorIds": ids, "daCatalogId": "",
            "das": [{"text": "全国", "value": "000000000000"}],
            "showType": "1", "dts": [dts], "rootId": root,
        }

    gets = {
        "tree_root.json": ("new/queryIndexTreeAsync", {"pid": annual, "code": 3}),
        "indicators_rates.json": ("new/queryIndicatorsByCid", {"cid": rates, "dt": "", "name": ""}),
    }
    posts = {
        "data_rates.json": body(rates, [
            "3d4006d356d94bdd9d75700b9788e230",
            "ee4b8be1ad68498e81d9ecddf4d4f2de",
            "3969129b26a846968a7dddff5f326f55",
        ], "2020YY-2025YY", annual),
        "data_total_pop.json": body(pop, ["806083491dbe46a08995783945a30b9d"], "2020YY-2025YY", annual),
        "data_cpi_monthly.json": body(cpi, ["4ae9047687934a6390984c21d6ddab96"], "202510MM-202512MM", monthly),
        "data_gdp_quarterly.json": body(gdp, ["d22612f09aeb4241bc557ef0ac61b3ba"], "202503SS-202504SS", quarterly),
        "error_bad_dts.json": body(rates, ["3d4006d356d94bdd9d75700b9788e230"], "2020-2025", annual),
    }
    for fname, (path, params) in gets.items():
        time.sleep(1)
        r = client.get(base + path, params=params)
        (out / fname).write_text(r.text, encoding="utf-8")
        print(f"nbs {fname}: HTTP {r.status_code} -> {out / fname}")
    for fname, payload in posts.items():
        time.sleep(1)
        r = client.post(base + "stream/esData", json=payload)
        (out / fname).write_text(r.text, encoding="utf-8")
        print(f"nbs {fname}: HTTP {r.status_code} -> {out / fname}")


CAPTURES = {
    "worldbank": capture_worldbank,
    "eastmoney": capture_eastmoney,
    "eastmoney_kline": capture_eastmoney_kline,
    "tencent_kline": capture_tencent_kline,
    "nbs": capture_nbs,
}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("provider", choices=[*CAPTURES, "all"])
    a = p.parse_args()
    for name, fn in CAPTURES.items():
        if a.provider in (name, "all"):
            fn()


if __name__ == "__main__":
    main()
