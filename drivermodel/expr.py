"""Tiny safe expression evaluator for driver-model formulas (no eval/exec of arbitrary code).

Allowed: numbers, names, + - * / ** %, comparisons, `a if c else b`, min/max/abs/sqrt/choose,
and `prev.name` for the previous year's value of a computed line.
"""
from __future__ import annotations

import ast
import math
import operator as op

_BIN = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Pow: op.pow, ast.Mod: op.mod}
_UN = {ast.USub: op.neg, ast.UAdd: op.pos}
_CMP = {ast.Lt: op.lt, ast.Gt: op.gt, ast.LtE: op.le, ast.GtE: op.ge, ast.Eq: op.eq, ast.NotEq: op.ne}
_FN = {"min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "choose": lambda i, *a: a[int(i) - 1]}
_CACHE: dict[str, ast.AST] = {}


class Prev:
    def __init__(self, d): self._d = d
    def get(self, k):
        if k not in self._d:
            raise KeyError(f"prev.{k} is not available")
        return self._d[k]


def _tree(src: str):
    if src not in _CACHE:
        _CACHE[src] = ast.parse(src, mode="eval").body
    return _CACHE[src]


def _ev(n, env):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return float(n.value)
    if isinstance(n, ast.Name):
        if n.id not in env:
            raise KeyError(n.id)
        return env[n.id]
    if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
        return _BIN[type(n.op)](_ev(n.left, env), _ev(n.right, env))
    if isinstance(n, ast.UnaryOp) and type(n.op) in _UN:
        return _UN[type(n.op)](_ev(n.operand, env))
    if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in _CMP:
        return _CMP[type(n.ops[0])](_ev(n.left, env), _ev(n.comparators[0], env))
    if isinstance(n, ast.IfExp):
        return _ev(n.body, env) if _ev(n.test, env) else _ev(n.orelse, env)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FN and not n.keywords:
        return _FN[n.func.id](*[_ev(a, env) for a in n.args])
    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "prev":
        return env["prev"].get(n.attr)
    raise ValueError(f"unsupported syntax: {ast.dump(n)[:60]}")


def evaluate(src: str, env: dict) -> float:
    return _ev(_tree(src), env)
