import pytest

from statapp.periods import period_freq, period_range, shift_period, validate_period


@pytest.mark.parametrize("p,f", [("2026-01", "M"), ("2026-12", "M"), ("2026-Q4", "Q"), ("2025", "A")])
def test_validate_ok(p, f):
    validate_period(p, f)


@pytest.mark.parametrize("p,f", [
    ("2026-00", "M"), ("2026-13", "M"), ("2026-Q0", "Q"), ("2026-Q5", "Q"),
    ("2026", "M"), ("2026-01", "A"), ("26", "A"), ("2026-1", "M"), ("", "A"),
])
def test_validate_bad(p, f):
    with pytest.raises(ValueError):
        validate_period(p, f)


def test_validate_unknown_freq():
    with pytest.raises(ValueError):
        validate_period("2026", "X")


def test_period_freq():
    assert period_freq("2026-03") == "M"
    assert period_freq("2026-Q3") == "Q"
    assert period_freq("2026") == "A"
    with pytest.raises(ValueError):
        period_freq("2026-14")


@pytest.mark.parametrize("p,n,exp", [
    ("2026-01", -1, "2025-12"), ("2025-12", 1, "2026-01"), ("2026-03", -15, "2024-12"),
    ("2026-Q1", -1, "2025-Q4"), ("2025-Q4", 1, "2026-Q1"), ("2025-Q2", 0, "2025-Q2"),
    ("2025", 1, "2026"), ("2025", -10, "2015"),
])
def test_shift(p, n, exp):
    assert shift_period(p, n) == exp


def test_range():
    assert period_range("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert period_range("2025-Q3", "2026-Q1") == ["2025-Q3", "2025-Q4", "2026-Q1"]
    assert period_range("2020", "2022") == ["2020", "2021", "2022"]
    assert period_range("2020", "2020") == ["2020"]
    assert period_range("2021", "2020") == []


def test_range_mixed_freq():
    with pytest.raises(ValueError):
        period_range("2020", "2021-Q1")
