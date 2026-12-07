"""Offline checks of the static frontend: assets exist and local references resolve."""
import re
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd
import pytest

from statapp import db, sitebuild
from statapp.models import DatasetDef, SeriesDef

WEB = Path(sitebuild.__file__).parent / "web"
IMPORT_RE = re.compile(r"""(?:import\s[^'"]*?from\s*|import\s*\(\s*|import\s+)['"](\.{1,2}/[^'"]+)['"]""")


class _Refs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k in ("src", "href") and v:
                self.refs.append(v)


def _is_local(ref):
    return not re.match(r"^([a-z][a-z0-9+.-]*:|//|#|/)", ref, re.I)


@pytest.fixture
def built(tmp_path):
    path = tmp_path / "t.db"
    c = db.connect(path)
    db.upsert_dataset(c, DatasetDef(id="demo", name="Demo", name_zh="示例", provider="x", frequency="A",
                                    series=(SeriesDef("a", "A", "%", code="A"),)))
    db.upsert_observations(c, "demo", pd.DataFrame([("a", "2024", 1.0)], columns=["series_id", "period", "value"]))
    out = tmp_path / "site"
    sitebuild.build_site(c, out, db_path=path)
    c.close()
    return out


def test_index_and_vendor_built(built):
    assert (built / "index.html").exists()
    assert (built / "vendor" / "echarts.min.js").stat().st_size > 100_000
    assert (built / "data" / "catalog.json").exists()


def test_html_local_refs_resolve(built):
    p = _Refs()
    p.feed((built / "index.html").read_text(encoding="utf-8"))
    local = [r for r in p.refs if _is_local(r)]
    assert "styles.css" in local and "js/app.js" in local
    for ref in local:
        assert (built / ref.split("#")[0].split("?")[0]).exists(), ref


def test_js_imports_resolve_and_are_relative():
    files = list(WEB.glob("js/**/*.js"))
    assert files
    for f in files:
        src = f.read_text(encoding="utf-8")
        for spec in IMPORT_RE.findall(src):
            assert (f.parent / spec).resolve().exists(), f"{f.name}: {spec}"
        assert not re.search(r"""(?:fetch\(|src=|href=)\s*['"]/(?!/)""", src), f"absolute URL in {f.name}"
        assert "http://" not in src.replace("http://www.w3.org/2000/svg", "")


def test_required_modules_present():
    for name in ["index.html", "styles.css", "js/app.js", "js/i18n.js", "js/data.js", "js/format.js", "js/charts.js",
                 "js/views/home.js", "js/views/dataset.js", "js/views/cpi.js", "js/views/population.js", "js/views/sse.js",
                 "js/views/registry.js", "vendor/echarts.min.js", "vendor/README.md"]:
        assert (WEB / name).exists(), name
