from __future__ import annotations

import json
import threading

import httpx
import pandas as pd
import pytest
from typer.testing import CliRunner

from statapp import cli
from statapp.models import OBS_COLUMNS
from statapp.providers import Provider, ProviderError

YAML = """
id: tiny
name: Tiny set
name_zh: 小数据集
provider: fake
frequency: A
series:
  - {id: x, name: X, name_zh: 指标, unit: u, code: X}
  - {id: dx, name: dX, unit: u, derived: "x - lag(x, 1)"}
"""
YAML2 = YAML.replace("id: tiny", "id: other").replace("Tiny set", "Other set")

runner = CliRunner()


class Fake(Provider):
    name = "fake"
    fail = False

    def fetch(self, codes, frequency, params, since=None):
        if Fake.fail:
            raise ProviderError("boom")
        return pd.DataFrame(
            [("x", str(2015 + i), float(i * i)) for i in range(10)], columns=OBS_COLUMNS)


@pytest.fixture
def env(tmp_path, monkeypatch):
    d = tmp_path / "ds"
    d.mkdir()
    (d / "tiny.yaml").write_text(YAML, encoding="utf-8")
    Fake.fail = False
    monkeypatch.setattr(cli, "PROVIDER_FACTORY", lambda name: Fake())
    dbp = tmp_path / "sub" / "stats.db"

    def run(*args):
        return runner.invoke(cli.app, ["--db", str(dbp), "--datasets-dir", str(d), *args])

    run.db, run.dir, run.tmp = dbp, d, tmp_path
    return run


def test_list_before_and_after_update(env):
    r = env("list")
    assert r.exit_code == 0, r.output
    assert "tiny" in r.output and "Tiny set" in r.output
    assert not env.db.exists()
    assert env("update").exit_code == 0
    r = env("list")
    assert "2024" in r.output and "20" in r.output.splitlines()[-1]
    assert "T" in r.output.splitlines()[-1]  # ISO timestamp


def test_update_ok_and_failure(env):
    r = env("update", "tiny")
    assert r.exit_code == 0
    assert "tiny" in r.output and "OK" in r.output and "fake" in r.output and "rows=" in r.output
    Fake.fail = True
    r = env("update")
    assert r.exit_code == 1
    assert "FAILED" in r.output and "boom" in r.output


def test_update_unknown_id(env):
    r = env("update", "nope")
    assert r.exit_code == 2
    assert "nope" in r.output
    assert not env.db.exists()


def test_show(env):
    env("update")
    r = env("show", "tiny", "--last", "3")
    assert r.exit_code == 0
    lines = r.output.strip().splitlines()
    assert lines[0].split() == ["period", "x", "dx"]
    assert len(lines) == 2 + 3
    assert lines[-1].split() == ["2024", "81", "17"]
    r = env("show", "tiny", "--series", "x", "--all")
    lines = r.output.strip().splitlines()
    assert lines[0].split() == ["period", "x"] and len(lines) == 2 + 10
    assert env("show", "tiny", "--series", "zz").exit_code == 2
    assert env("show", "missing").exit_code == 2


def test_show_missing_db(env):
    r = env("show", "tiny")
    assert r.exit_code == 2
    assert "stats update" in r.output
    assert "Traceback" not in r.output
    assert not env.db.exists() and not env.db.parent.exists()
    assert env("export", "tiny").exit_code == 2
    assert not env.db.exists()


def test_export_csv_json(env):
    env("update")
    f = env.tmp / "o.csv"
    assert env("export", "tiny", "-o", str(f)).exit_code == 0
    raw = f.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("utf-8-sig").splitlines()[0] == "period,x,dx"
    j = env.tmp / "o.json"
    assert env("export", "tiny", "--format", "json", "-o", str(j)).exit_code == 0
    assert json.loads(j.read_text(encoding="utf-8"))["id"] == "tiny"
    r = env("export", "tiny")
    assert r.output.splitlines()[0] == "period,x,dx" and "2024,81.0,17.0" in r.output
    r = env("export", "tiny", "-f", "json")
    assert json.loads(r.output)["periods"][-1] == "2024"
    assert env("export", "tiny", "-f", "xml").exit_code == 2


def test_build_site(env):
    (env.dir / "other.yaml").write_text(YAML2, encoding="utf-8")
    out = env.tmp / "site"
    r = env("build-site", "--out", str(out))
    assert r.exit_code == 0, r.output
    assert "2 datasets" in r.output
    cat = json.loads((out / "data" / "catalog.json").read_text(encoding="utf-8"))
    assert {d["id"] for d in cat["datasets"]} == {"tiny", "other"}  # never updated, still listed
    assert (out / "data" / "stats.db").exists()
    out2 = env.tmp / "site2"
    assert env("build-site", "--out", str(out2), "--no-db").exit_code == 0
    assert not (out2 / "data" / "stats.db").exists()


def test_build_site_refusal(env):
    out = env.tmp / "precious"
    out.mkdir()
    (out / "keep.txt").write_text("x")
    r = env("build-site", "--out", str(out))
    assert r.exit_code == 2
    assert "refusing" in r.output
    assert (out / "keep.txt").exists()


def test_make_server(env):
    env("build-site", "--out", str(env.tmp / "site"))
    srv = cli.make_server(env.tmp / "site", 0)
    assert srv.server_address[0] == "127.0.0.1"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        r = httpx.get(base + "/data/catalog.json")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/json")
        assert r.json()["datasets"][0]["id"] == "tiny"
        r = httpx.get(base + "/data/tiny.csv")
        assert r.headers["content-type"] == "text/csv; charset=utf-8"
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(5)
