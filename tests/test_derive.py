
import pandas as pd
import pytest

from statapp.derive import ExpressionError, compute_derived, evaluate, parse_expression, referenced_series
from statapp.loader import load_dataset
from statapp.models import OBS_COLUMNS, DatasetDef, SeriesDef


def S(d):
    return pd.Series(d, dtype=float)


def test_arithmetic():
    data = {"x": S({"2020": 10, "2021": 20}), "y": S({"2020": 4, "2021": 5})}
    r = evaluate("-(x + y) * 2 / 4 - 1", data)
    assert r.to_dict() == {"2020": -8.0, "2021": -13.5}


def test_abs_sum():
    data = {"x": S({"2020": -3, "2021": 2}), "y": S({"2020": 1, "2021": 1})}
    assert evaluate("abs(x)", data).to_dict() == {"2020": 3.0, "2021": 2.0}
    assert evaluate("sum(x, y, 10)", data).to_dict() == {"2020": 8.0, "2021": 13.0}


def test_lag_annual_and_monthly():
    a = S({"2019": 1, "2020": 2, "2021": 4})
    assert evaluate("x - lag(x, 1)", {"x": a}).to_dict() == {"2020": 1.0, "2021": 2.0}
    m = S({"2025-11": 1, "2025-12": 2, "2026-01": 5})
    assert evaluate("x - lag(x, 1)", {"x": m}).to_dict() == {"2025-12": 1.0, "2026-01": 3.0}
    assert evaluate("x - lag(x, 12)", {"x": S({"2025-01": 1, "2026-01": 4})}).to_dict() == {"2026-01": 3.0}
    q = S({"2025-Q4": 1, "2026-Q1": 3})
    assert evaluate("x / lag(x, 1)", {"x": q}).to_dict() == {"2026-Q1": 3.0}


def test_avg_missing_dropped():
    data = {"x": S({"2019": 10, "2020": 20, "2021": 30}), "y": S({"2020": 2, "2021": 4})}
    assert evaluate("avg(x, y)", data).to_dict() == {"2020": 11.0, "2021": 17.0}
    # first period has no lag -> dropped, result sorted
    r = evaluate("avg(x, lag(x, 1))", data)
    assert list(r.index) == ["2020", "2021"] and r.tolist() == [15.0, 25.0]


def test_inf_dropped_and_sorted():
    data = {"x": S({"2021": 1, "2020": 1}), "y": S({"2020": 0, "2021": 2})}
    r = evaluate("x / y", data)
    assert r.to_dict() == {"2021": 0.5}


def test_chained_derived():
    ds = DatasetDef(
        id="d", name="D", provider="p", frequency="A",
        series=(
            SeriesDef(id="c", name="C", unit="u", derived="b * 2"),  # declared before its dependency
            SeriesDef(id="b", name="B", unit="u", derived="a + 1"),
            SeriesDef(id="a", name="A", unit="u", code="X"),
        ),
    )
    obs = pd.DataFrame({"series_id": ["a", "a"], "period": ["2020", "2021"], "value": [1.0, 2.0]})
    out = compute_derived(ds, obs)
    assert list(out.columns) == OBS_COLUMNS
    got = {(r.series_id, r.period): r.value for r in out.itertuples()}
    assert got == {("b", "2020"): 2.0, ("b", "2021"): 3.0, ("c", "2020"): 4.0, ("c", "2021"): 6.0}


@pytest.mark.parametrize("expr", [
    "__import__('os')", "x.real", "x ** 2", "foo(x)", "x[0]", "x % 2", "'a'", "True", "x if y else z",
    "lambda: 1", "[x]", "x < y", "-x + +y", "lag(x)", "lag(x, 1.5)", "lag(x, y)", "lag(x, n=1)",
    "avg()", "abs(x, y)", "x +", "", "(x).real()", "x.lag(1)", "sum(x for x in y)", "x // 2", "~x",
])
def test_rejected(expr):
    with pytest.raises(ExpressionError):
        parse_expression(expr)


def test_unknown_name():
    with pytest.raises(ExpressionError, match="unknown series"):
        evaluate("x + nope", {"x": S({"2020": 1})})


def test_scalar_only_rejected():
    with pytest.raises(ExpressionError):
        evaluate("1 + 2", {})


def test_referenced_series():
    assert referenced_series("a * avg(b, lag(c, 1)) / 1000 + a") == {"a", "b", "c"}


def test_expression_error_is_valueerror():
    assert issubclass(ExpressionError, ValueError)


def test_compute_derived_population(tmp_path):
    ds = DatasetDef(
        id="pop", name="Pop", provider="nbs", frequency="A",
        series=(
            SeriesDef(id="total_pop", name="Pop", unit="10k", code="A1"),
            SeriesDef(id="birth_rate", name="BR", unit="permille", code="A2"),
            SeriesDef(id="death_rate", name="DR", unit="permille", code="A3"),
            SeriesDef(id="births", name="B", unit="10k", derived="birth_rate * avg(total_pop, lag(total_pop, 1)) / 1000"),
            SeriesDef(id="deaths", name="D", unit="10k", derived="death_rate * avg(total_pop, lag(total_pop, 1)) / 1000"),
            SeriesDef(id="net_increase", name="N", unit="10k", derived="births - deaths"),
        ),
    )
    rows = []
    for p, pop, br, dr in [("2019", 100000, 10, 7), ("2020", 100200, 12, 8), ("2021", 100400, 10, 5)]:
        rows += [("total_pop", p, pop), ("birth_rate", p, br), ("death_rate", p, dr)]
    out = compute_derived(ds, pd.DataFrame(rows, columns=OBS_COLUMNS))
    assert set(out.series_id) == {"births", "deaths", "net_increase"}
    got = {(r.series_id, r.period): r.value for r in out.itertuples()}
    # 2019 has no previous year -> nothing. 2020 avg=100100, 2021 avg=100300
    assert set(p for _, p in got) == {"2020", "2021"}
    assert got[("births", "2020")] == pytest.approx(12 * 100100 / 1000)  # 1201.2
    assert got[("births", "2021")] == pytest.approx(10 * 100300 / 1000)  # 1003.0
    assert got[("deaths", "2020")] == pytest.approx(800.8)
    assert got[("deaths", "2021")] == pytest.approx(501.5)
    assert got[("net_increase", "2020")] == pytest.approx(400.4)
    assert got[("net_increase", "2021")] == pytest.approx(501.5)


def test_compute_derived_no_derived_and_missing_inputs():
    ds = DatasetDef(id="d", name="D", provider="p", frequency="A",
                    series=(SeriesDef(id="a", name="A", unit="u", code="X"),))
    out = compute_derived(ds, pd.DataFrame(columns=OBS_COLUMNS))
    assert out.empty and list(out.columns) == OBS_COLUMNS
    ds2 = DatasetDef(id="d", name="D", provider="p", frequency="A", series=(
        SeriesDef(id="a", name="A", unit="u", code="X"),
        SeriesDef(id="b", name="B", unit="u", derived="a + 1")))
    assert compute_derived(ds2, pd.DataFrame(columns=OBS_COLUMNS)).empty


def test_shipped_population_computes():
    from statapp.loader import DEFAULT_DATASET_DIR
    ds = load_dataset(DEFAULT_DATASET_DIR / "china_population.yaml")
    obs = pd.DataFrame([("total_pop", "2020", 100.0), ("total_pop", "2021", 110.0),
                        ("birth_rate", "2021", 10.0), ("death_rate", "2021", 5.0)], columns=OBS_COLUMNS)
    out = compute_derived(ds, obs)
    got = {r.series_id: r.value for r in out.itertuples()}
    assert got["births"] == pytest.approx(1.05) and got["net_increase"] == pytest.approx(0.525)
