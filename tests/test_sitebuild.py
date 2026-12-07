import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from statapp import db, sitebuild
from statapp.models import DatasetDef, SeriesDef


def obs(rows):
    return pd.DataFrame(rows, columns=["series_id", "period", "value"])


@pytest.fixture(autouse=True)
def no_web(monkeypatch, tmp_path):
    monkeypatch.setattr(sitebuild, "WEB_DIR", tmp_path / "nonexistent-web")


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "src" / "t.db"
    c = db.connect(path)
    db.upsert_dataset(c, DatasetDef(
        id="zeta_annual", name="Annual demo", name_zh="年度示例", provider="x", frequency="A",
        source="Src", source_url="http://x", description="d",
        series=(SeriesDef("pop", "Population", "persons", code="P", name_zh="人口"),)))
    db.upsert_dataset(c, DatasetDef(
        id="alpha_monthly", name="Monthly demo", name_zh="月度示例", provider="x", frequency="M",
        series=(SeriesDef("a", "Alpha", "%", code="A", name_zh="甲"),
                SeriesDef("b", "Beta", "index", code="B"),
                SeriesDef("c", "Gamma", "%", derived="a-b"),
                SeriesDef("empty", "Empty", "%", code="E"))))
    db.upsert_observations(c, "alpha_monthly", obs([
        ("a", "2026-01", 1.5), ("a", "2026-03", 0.1 + 0.2), ("b", "2026-02", 100.0),
        ("b", "2026-03", 101.0)]))
    db.upsert_observations(c, "zeta_annual", obs([("pop", "2024", 1.4e9), ("pop", "2025", 1.41e9)]))
    c.close()
    return path


@pytest.fixture
def conn(db_path):
    c = db.connect(db_path)
    yield c
    c.close()


def test_catalog(conn):
    cat = sitebuild.build_catalog(conn, generated_at="2026-01-01T00:00:00Z")
    assert cat["version"] == 1 and cat["generated_at"] == "2026-01-01T00:00:00Z"
    assert [d["id"] for d in cat["datasets"]] == ["alpha_monthly", "zeta_annual"]
    m = cat["datasets"][0]
    assert m["file"] == "data/alpha_monthly.json" and m["csv"] == "data/alpha_monthly.csv"
    assert m["latest_period"] == "2026-03" and m["frequency"] == "M" and m["name_zh"] == "月度示例"
    assert set(m) >= {"id", "name", "name_zh", "description", "frequency", "source", "source_url",
                      "last_updated", "latest_period", "file", "csv", "series"}
    s = {x["id"]: x for x in m["series"]}
    assert list(s) == ["a", "b", "c", "empty"]
    assert (s["a"]["first"], s["a"]["last"], s["a"]["count"]) == ("2026-01", "2026-03", 2)
    assert (s["b"]["first"], s["b"]["count"]) == ("2026-02", 2)
    assert s["c"]["derived"] is True and s["a"]["derived"] is False
    assert (s["empty"]["first"], s["empty"]["last"], s["empty"]["count"]) == (None, None, 0)
    assert s["a"]["name_zh"] == "甲" and s["a"]["unit"] == "%"
    assert cat["datasets"][1]["source"] == "Src"
    assert sitebuild.build_catalog(conn)["generated_at"].endswith("Z")


def test_export_dataset_alignment(conn):
    doc = sitebuild.export_dataset(conn, "alpha_monthly")
    assert doc == {
        "version": 1, "id": "alpha_monthly", "frequency": "M",
        "periods": ["2026-01", "2026-02", "2026-03"],
        "series": {"a": [1.5, None, 0.3], "b": [None, 100.0, 101.0], "c": [None, None, None],
                   "empty": [None, None, None]}}
    with pytest.raises(KeyError):
        sitebuild.export_dataset(conn, "nope")


def test_build_site_files(conn, db_path, tmp_path):
    out = tmp_path / "site"
    cat = sitebuild.build_site(conn, out, db_path=db_path)
    assert json.loads((out / "data" / "catalog.json").read_text("utf-8")) == cat
    raw = (out / "data" / "alpha_monthly.json").read_text("utf-8")
    assert " " not in raw and "\n" not in raw
    assert json.loads(raw)["series"]["a"] == [1.5, None, 0.3]
    cat_raw = (out / "data" / "catalog.json").read_text("utf-8")
    assert "月度示例" in cat_raw and "\\u" not in cat_raw
    b = (out / "data" / "alpha_monthly.csv").read_bytes()
    assert b.startswith(b"\xef\xbb\xbf")
    lines = b.decode("utf-8-sig").splitlines()
    assert lines == ["period,a,b,c,empty", "2026-01,1.5,,,", "2026-02,,100.0,,", "2026-03,0.3,101.0,,"]
    assert (out / "data" / "zeta_annual.csv").read_text("utf-8-sig").splitlines()[0] == "period,pop"
    assert (out / ".nojekyll").exists()
    copy = sqlite3.connect(out / "data" / "stats.db")
    assert copy.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 6
    copy.close()


def test_no_db_copy_without_db_path(conn, tmp_path):
    sitebuild.build_site(conn, tmp_path / "site")
    assert not (tmp_path / "site" / "data" / "stats.db").exists()


def test_placeholder_index(conn, tmp_path):
    sitebuild.build_site(conn, tmp_path / "site")
    page = (tmp_path / "site" / "index.html").read_text("utf-8")
    assert "<h1>Public statistics</h1>" in page
    assert "Monthly demo" in page and "data/zeta_annual.json" in page and "年度示例" in page


def test_web_dir_copied(conn, tmp_path, monkeypatch):
    web = tmp_path / "web"
    (web / "js").mkdir(parents=True)
    (web / "index.html").write_text("REAL", encoding="utf-8")
    (web / "js" / "app.js").write_text("x", encoding="utf-8")
    monkeypatch.setattr(sitebuild, "WEB_DIR", web)
    sitebuild.build_site(conn, tmp_path / "site")
    assert (tmp_path / "site" / "index.html").read_text() == "REAL"
    assert (tmp_path / "site" / "js" / "app.js").exists()


def test_rebuild_and_clean(conn, tmp_path):
    out = tmp_path / "site"
    sitebuild.build_site(conn, out)
    (out / "stale.txt").write_text("old")
    (out / "data" / "stale.json").write_text("{}")
    sitebuild.build_site(conn, out)
    assert not (out / "stale.txt").exists() and not (out / "data" / "stale.json").exists()
    assert (out / "data" / "catalog.json").exists()
    (out / "keep.txt").write_text("k")
    sitebuild.build_site(conn, out, clean=False)
    assert (out / "keep.txt").exists()


def test_build_into_existing_empty_dir(conn, tmp_path):
    out = tmp_path / "empty"
    out.mkdir()
    sitebuild.build_site(conn, out)
    assert (out / ".nojekyll").exists()


def test_refuse_root(conn):
    root = Path(Path.cwd().anchor)
    with pytest.raises(ValueError):
        sitebuild.build_site(conn, root)


def test_refuse_home(conn, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / "doc.txt").write_text("x")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    with pytest.raises(ValueError):
        sitebuild.build_site(conn, home)
    assert (home / "doc.txt").exists()


def test_refuse_cwd(conn, tmp_path, monkeypatch):
    d = tmp_path / "work"
    d.mkdir()
    (d / ".nojekyll").write_text("")  # even a marked dir is refused when it is the cwd
    monkeypatch.chdir(d)
    with pytest.raises(ValueError):
        sitebuild.build_site(conn, d)
    with pytest.raises(ValueError):
        sitebuild.build_site(conn, Path("."))
    assert (d / ".nojekyll").exists()


def test_refuse_unmarked_nonempty(conn, tmp_path):
    d = tmp_path / "precious"
    d.mkdir()
    (d / "thesis.docx").write_text("x")
    with pytest.raises(ValueError):
        sitebuild.build_site(conn, d)
    assert (d / "thesis.docx").exists()
    sitebuild.build_site(conn, d, clean=False)  # explicit opt-out is allowed
    assert (d / ".nojekyll").exists()
