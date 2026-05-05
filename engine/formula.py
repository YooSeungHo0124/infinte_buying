"""평단 기반 가격 공식의 안전한 평가기.

룰북의 price_formula / trigger_formula는 다음 변수만 사용 가능:
    avg, prev_close, price, progress
숫자, +-*/, min/max, 괄호만 허용.
"""

from __future__ import annotations

import ast
import operator
from typing import Mapping

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}
_FUNCS = {"min": min, "max": max, "abs": abs}
_VARS_ALLOWED = {"avg", "prev_close", "price", "progress"}


def evaluate(expr: str, vars: Mapping[str, float]) -> float:
    """expr을 vars 컨텍스트에서 평가하여 float 반환."""
    tree = ast.parse(expr, mode="eval")
    return float(_eval(tree.body, vars))


def _eval(node, vars):
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"상수 타입 불허: {type(node.value).__name__}")
    if isinstance(node, ast.Name):
        if node.id not in _VARS_ALLOWED:
            raise ValueError(f"허용되지 않은 변수: {node.id}")
        if node.id not in vars:
            raise KeyError(f"변수 미제공: {node.id}")
        return vars[node.id]
    if isinstance(node, ast.BinOp):
        op = _OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"허용되지 않은 연산: {type(node.op).__name__}")
        return op(_eval(node.left, vars), _eval(node.right, vars))
    if isinstance(node, ast.UnaryOp):
        op = _OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"허용되지 않은 단항 연산: {type(node.op).__name__}")
        return op(_eval(node.operand, vars))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS:
            raise ValueError("허용되지 않은 함수 호출")
        args = [_eval(a, vars) for a in node.args]
        return _FUNCS[node.func.id](*args)
    raise ValueError(f"허용되지 않은 노드: {type(node).__name__}")
