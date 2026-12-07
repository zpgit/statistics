from pathlib import Path

import pytest
import yaml

from statapp.loader import DEFAULT_DATASET_DIR, DatasetConfigError, load_dataset, load_datasets

GOOD = {
    "id": "demo",
    "name": "Demo",
    "provider": "nbs",
    "frequency": "A",
    "params": {"dbcode": "hgnd"},
    "series": [
        {"id": "a", "code": "X1", "name": "A", "unit": "u"},
        {"id": "b", "code": "X2", "name": "B", "unit": "u"},
        {"id": "c", "name": "C", "unit": "u", "derived": "a - lag(b, 1)"},
    ],
    "fallback": {"provider": "worldbank", "params": {"country": "CHN"}, "series": [{"id": "a", "code": "W1"}]},
}


def write(tmp_path: Path, doc, name="d.yaml") -> Path:
    p = tmp_path / name
    p.write_text(doc if isinstance(doc, str) else yaml.safe_dump(doc), encoding="utf-8")
    return p


def mutated(**changes):
    d = yaml.safe_load(yaml.safe_dump(GOOD))
    for k, v in changes.items():
        if v is None:
            d.pop(k)
        else:
            d[k] = v
    return d


def test_good(tmp_path):
    ds = load_dataset(write(tmp_path, GOOD))
    assert ds.id == "demo" and ds.frequency == "A"
    assert [s.id for s in ds.series] == ["a", "b", "c"]
    assert ds.codes() == {"a": "X1", "b": "X2"}
    assert ds.series[2].is_derived
    assert ds.fallback.provider == "worldbank" and ds.fallback.codes == {"a": "W1"}
    assert ds.fallback.params == {"country": "CHN"}


def test_unregistered_provider_ok(tmp_path):
    load_dataset(write(tmp_path, mutated(provider="no_such_provider")))


def bad_series(**over):
    s = [dict(x) for x in GOOD["series"]]
    return s, over


CASES = {
    "missing id": (mutated(id=None), "id"),
    "missing name": (mutated(name=None), "name"),
    "missing provider": (mutated(provider=None), "provider"),
    "missing frequency": (mutated(frequency=None), "frequency"),
    "missing series": (mutated(series=None), "series"),
    "bad frequency": (mutated(frequency="D"), "frequency"),
    "bad id": (mutated(id="Bad-Id"), "id"),
    "unknown top key": (mutated(provder="x"), "provder"),
    "unknown series key": (mutated(series=[{"id": "a", "code": "X", "name": "A", "unit": "u", "unt": "x"}]), "unt"),
    "duplicate series": (mutated(series=[GOOD["series"][0], GOOD["series"][0]]), "duplicate"),
    "bad series id": (mutated(series=[{"id": "1a", "code": "X", "name": "A", "unit": "u"}]), "series[0].id"),
    "both code and derived": (mutated(series=[{"id": "a", "code": "X", "derived": "1+1", "name": "A", "unit": "u"}]), "code/derived"),
    "neither code nor derived": (mutated(series=[{"id": "a", "name": "A", "unit": "u"}]), "code/derived"),
    "missing series name": (mutated(series=[{"id": "a", "code": "X", "unit": "u"}]), "series[0].name"),
    "bad expression": (mutated(series=[GOOD["series"][0], {"id": "d", "name": "D", "unit": "u", "derived": "a ** 2"}]), "derived"),
    "unknown reference": (mutated(series=[GOOD["series"][0], {"id": "d", "name": "D", "unit": "u", "derived": "a + zzz"}]), "zzz"),
    "cycle": (mutated(series=[
        GOOD["series"][0],
        {"id": "d", "name": "D", "unit": "u", "derived": "e + a"},
        {"id": "e", "name": "E", "unit": "u", "derived": "d + a"},
    ], fallback=None), "cycle"),
    "self cycle": (mutated(series=[{"id": "d", "name": "D", "unit": "u", "derived": "lag(d, 1)"}], fallback=None), "cycle"),
    "fallback unknown id": (mutated(fallback={"provider": "w", "series": [{"id": "nope", "code": "X"}]}), "nope"),
    "fallback derived id": (mutated(fallback={"provider": "w", "series": [{"id": "c", "code": "X"}]}), "derived"),
    "fallback missing provider": (mutated(fallback={"series": [{"id": "a", "code": "X"}]}), "fallback.provider"),
    "fallback unknown key": (mutated(fallback={"provider": "w", "series": [{"id": "a", "code": "X"}], "extra": 1}), "extra"),
    "fallback entry unknown key": (mutated(fallback={"provider": "w", "series": [{"id": "a", "code": "X", "x": 1}]}), "fallback.series[0].x"),
}


@pytest.mark.parametrize("case", CASES)
def test_errors(tmp_path, case):
    doc, needle = CASES[case]
    p = write(tmp_path, doc, "bad.yaml")
    with pytest.raises(DatasetConfigError) as ei:
        load_dataset(p)
    assert "bad.yaml" in str(ei.value)
    assert needle in str(ei.value)


def test_invalid_yaml_and_non_mapping(tmp_path):
    with pytest.raises(DatasetConfigError, match="bad.yaml"):
        load_dataset(write(tmp_path, "id: [unclosed", "bad.yaml"))
    with pytest.raises(DatasetConfigError, match="mapping"):
        load_dataset(write(tmp_path, "- a\n- b\n", "bad.yaml"))


def test_load_datasets_sorted_and_duplicates(tmp_path):
    write(tmp_path, mutated(id="zeta"), "b.yml")
    write(tmp_path, mutated(id="alpha"), "a.yaml")
    (tmp_path / "ignore.txt").write_text("x")
    assert list(load_datasets(tmp_path)) == ["alpha", "zeta"]
    write(tmp_path, mutated(id="alpha"), "c.yaml")
    with pytest.raises(DatasetConfigError, match="duplicate dataset id"):
        load_datasets(tmp_path)


def test_shipped_datasets_load():
    ds = load_datasets(DEFAULT_DATASET_DIR)
    assert {"china_cpi", "china_population"} <= set(ds)
    pop = ds["china_population"]
    assert pop.frequency == "A" and pop.provider == "nbs"
    assert {s.id for s in pop.derived_series()} == {"births", "deaths", "net_increase"}
    assert next(s for s in pop.series if s.id == "total_pop").scale == 10000
    assert pop.fallback.provider == "worldbank"
    assert set(pop.fallback.codes) == {"total_pop", "birth_rate", "death_rate"}
    cpi = ds["china_cpi"]
    assert cpi.frequency == "M" and cpi.provider == "eastmoney" and cpi.fallback is None


def test_fallback_scale(tmp_path):
    from statapp.loader import DatasetConfigError, load_dataset
    base = (
        "id: d\nname: D\nprovider: p\nfrequency: A\n"
        "series:\n  - { id: a, code: X, name: A, unit: u }\n"
        "fallback:\n  provider: q\n  series:\n    - { id: a, code: Y, scale: %s }\n"
    )
    f = tmp_path / "d.yaml"
    f.write_text(base % "0.0001", encoding="utf-8")
    assert load_dataset(f).fallback.scales == {"a": 0.0001}
    f.write_text(base % "0", encoding="utf-8")
    with pytest.raises(DatasetConfigError, match="scale"):
        load_dataset(f)


def test_series_scale(tmp_path):
    from statapp.loader import DatasetConfigError, load_dataset
    base = "id: d\nname: D\nprovider: p\nfrequency: A\nseries:\n  - { id: a, code: X, name: A, unit: u%s }\n"
    f = tmp_path / "d.yaml"
    f.write_text(base % ", scale: 10000", encoding="utf-8")
    assert load_dataset(f).series[0].scale == 10000.0
    f.write_text(base % "", encoding="utf-8")
    assert load_dataset(f).series[0].scale == 1.0
    f.write_text(base % ", scale: 0", encoding="utf-8")
    with pytest.raises(DatasetConfigError, match="scale"):
        load_dataset(f)
    f.write_text(base.replace("code: X", 'derived: "1"') % ", scale: 2", encoding="utf-8")
    with pytest.raises(DatasetConfigError, match="scale"):
        load_dataset(f)
