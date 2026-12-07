"""Safe evaluator for derived-series expressions (never uses eval/exec).

Grammar: numbers, series ids, ( ), + - * /, unary -, and calls to
lag(x, n), avg(a, b, ...), sum(a, b, ...), abs(x).
Missing values propagate as NaN (avg/sum are NaN if any argument is missing);
NaN/inf results are dropped.
"""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Mapping

import pandas as pd

from statapp.models import OBS_COLUMNS, DatasetDef
from statapp.periods import shift_period

Expr = ast.expr

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_FUNCS = {"lag", "avg", "sum", "abs"}


class ExpressionError(ValueError):
    """Invalid or unsupported derived-series expression."""


def _check(node: ast.AST) -> None:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ExpressionError(f"unsupported literal {node.value!r}")
    elif isinstance(node, ast.Name):
        pass
    elif isinstance(node, ast.BinOp):
        if type(node.op) not in _BINOPS:
            raise ExpressionError(f"unsupported operator {type(node.op).__name__}")
        _check(node.left)
        _check(node.right)
    elif isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, ast.USub):
            raise ExpressionError(f"unsupported unary operator {type(node.op).__name__}")
        _check(node.operand)
    elif isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS:
            raise ExpressionError("unknown function; allowed: " + ", ".join(sorted(_FUNCS)))
        if node.keywords:
            raise ExpressionError("keyword arguments are not allowed")
        name, args = node.func.id, node.args
        if name == "lag":
            if len(args) != 2:
                raise ExpressionError("lag() takes (series, n)")
            n = args[1]
            if not (isinstance(n, ast.Constant) and type(n.value) is int):
                raise ExpressionError("lag() n must be an integer literal")
            _check(args[0])
            return
        if name == "abs" and len(args) != 1:
            raise ExpressionError("abs() takes one argument")
        if name in ("avg", "sum") and not args:
            raise ExpressionError(f"{name}() needs at least one argument")
        for a in args:
            _check(a)
    else:
        raise ExpressionError(f"unsupported construct {type(node).__name__}")


def parse_expression(expr: str) -> Expr:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as e:
        raise ExpressionError(f"syntax error in {expr!r}: {e.msg}") from None
    _check(tree.body)
    return tree.body


def _names(tree: ast.AST) -> set[str]:
    funcs = {id(c.func) for c in ast.walk(tree) if isinstance(c, ast.Call)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in funcs}


def referenced_series(expr: str) -> set[str]:
    return _names(parse_expression(expr))


def _frame(args: list) -> pd.DataFrame:
    series = [a for a in args if isinstance(a, pd.Series)]
    if not series:
        raise ExpressionError("avg()/sum() need at least one series argument")
    idx = series[0].index
    for s in series[1:]:
        idx = idx.union(s.index)
    return pd.DataFrame({i: (a.reindex(idx) if isinstance(a, pd.Series) else a) for i, a in enumerate(args)}, index=idx)


def _lag(x, n: int):
    if not isinstance(x, pd.Series):
        raise ExpressionError("lag() needs a series argument")
    if x.empty:
        return x
    return pd.Series(x.values, index=[shift_period(p, n) for p in x.index], dtype=float)


def _eval(node: ast.AST, data: Mapping[str, pd.Series]):
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in data:
            raise ExpressionError(f"unknown series {node.id!r}")
        return data[node.id].astype(float)
    if isinstance(node, ast.BinOp):
        left, right = _eval(node.left, data), _eval(node.right, data)
        if not isinstance(left, pd.Series) and not isinstance(right, pd.Series):
            if node.op.__class__ is ast.Div and right == 0:
                return math.nan
        return _BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp):
        return -_eval(node.operand, data)
    assert isinstance(node, ast.Call)
    name = node.func.id  # type: ignore[union-attr]
    if name == "lag":
        return _lag(_eval(node.args[0], data), node.args[1].value)  # type: ignore[attr-defined]
    args = [_eval(a, data) for a in node.args]
    if name == "abs":
        return abs(args[0])
    df = _frame(args)
    return df.mean(axis=1, skipna=False) if name == "avg" else df.sum(axis=1, skipna=False)


def evaluate(expr: str, data: Mapping[str, pd.Series]) -> pd.Series:
    result = _eval(parse_expression(expr), data)
    if not isinstance(result, pd.Series):
        raise ExpressionError(f"expression {expr!r} does not involve any series")
    result = result.astype(float).replace([math.inf, -math.inf], math.nan).dropna()
    result.index = result.index.astype(str)
    return result.sort_index()


def _order(ds: DatasetDef) -> list:
    """Derived series in dependency order (assumes no cycles, validated by loader)."""
    derived = {s.id: s for s in ds.derived_series()}
    done: list = []
    seen: set[str] = set()

    def visit(sid: str, stack: tuple[str, ...]) -> None:
        if sid in seen:
            return
        if sid in stack:
            raise ExpressionError(f"cyclic derived series: {' -> '.join(stack + (sid,))}")
        for dep in sorted(referenced_series(derived[sid].derived)):
            if dep in derived:
                visit(dep, stack + (sid,))
        seen.add(sid)
        done.append(derived[sid])

    for sid in derived:
        visit(sid, ())
    return done


def compute_derived(ds: DatasetDef, obs: pd.DataFrame) -> pd.DataFrame:
    data: dict[str, pd.Series] = {
        s.id: pd.Series(dtype=float) for s in ds.series
    }
    for sid, grp in obs.groupby("series_id"):
        data[str(sid)] = pd.Series(grp["value"].astype(float).values, index=grp["period"].astype(str).values)
    frames = []
    for s in _order(ds):
        res = evaluate(s.derived, data)
        data[s.id] = res
        frames.append(pd.DataFrame({"series_id": s.id, "period": res.index, "value": res.values}))
    if not frames:
        return pd.DataFrame(columns=OBS_COLUMNS)
    return pd.concat(frames, ignore_index=True)[OBS_COLUMNS]
