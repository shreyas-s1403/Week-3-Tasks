"""Safe AST-based calculator tool (implemented as Task B3 safe calculator).

Evaluates arithmetic expressions strictly via Python's ``ast`` module with an
explicit allowlist of operators, constants, and math functions. Never calls
``eval()`` or ``exec()``.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_EXPRESSION_LENGTH = 200
MAX_EXPONENT = 100
MAX_ABS_VALUE = 1e18
MAX_AST_NODES = 64

_BINARY_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_SAFE_FUNCTIONS: dict[str, Callable[..., float]] = {
    "abs": abs,
    "round": round,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "floor": math.floor,
    "ceil": math.ceil,
    "min": min,
    "max": max,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
}

_SAFE_CONSTANTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}

_PCT_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*%")


class CalculatorInput(BaseModel):
    """Schema for safe arithmetic evaluation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expression: str = Field(
        ...,
        min_length=1,
        max_length=MAX_EXPRESSION_LENGTH,
        description=(
            "A mathematical expression to evaluate safely, e.g. '2450 * 0.18', "
            "'2450 * (1 + 18/100)', 'sqrt(144) + 10', or '18% * 2450'. "
            "Supports +, -, *, /, //, %, **, parentheses, constants (pi, e), "
            "and safe functions (abs, round, sqrt, log, log10, floor, ceil, min, max, sin, cos, tan)."
        ),
    )

    @field_validator("expression")
    @classmethod
    def validate_expression(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("Expression cannot be empty.")
        # Normalize common currency/thousands formatting before safety checks
        cleaned = (
            value.replace("₹", "")
            .replace("$", "")
            .replace("€", "")
            .replace("£", "")
            .replace("×", "*")
            .replace("÷", "/")
            .replace("−", "-")
            .strip()
        )
        # Reject suspicious dunder/attribute/import keywords immediately
        if "__" in cleaned or ";" in cleaned:
            raise ValueError("Unsafe syntax detected in expression.")
        return cleaned


def _normalize_expression(expr: str) -> str:
    """Convert thousands-separator commas in numbers and percentage suffixes."""
    # Remove commas only when used as thousands separators (e.g., 2,450 -> 2450)
    # Keep function-arg commas like max(10, 20) intact.
    expr = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", expr)
    # Convert "18%" -> "(18/100)" only when % is followed by end, operator, or ')'
    # so modulo like "10 % 3" still works as modulo!
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%(?=\s*(?:$|[+\-*/),]))", r"(\1/100)", expr)
    return expr


def _safe_eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval_node(node.body)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError(f"Unsupported constant type: {type(node.value).__name__}")
        val = float(node.value)
        if abs(val) > MAX_ABS_VALUE or not math.isfinite(val):
            raise OverflowError("Numeric value exceeds safe limit.")
        return val

    if isinstance(node, ast.Name):
        if node.id in _SAFE_CONSTANTS:
            return _SAFE_CONSTANTS[node.id]
        raise ValueError(f"Unknown variable or constant: '{node.id}'.")

    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
        return float(op_fn(_safe_eval_node(node.operand)))

    if isinstance(node, ast.BinOp):
        op_fn = _BINARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
        left = _safe_eval_node(node.left)
        right = _safe_eval_node(node.right)

        if isinstance(node.op, ast.Pow):
            if abs(right) > MAX_EXPONENT:
                raise OverflowError(f"Exponent {right} exceeds safe limit ({MAX_EXPONENT}).")
            if left == 0 and right < 0:
                raise ZeroDivisionError("Cannot raise 0 to a negative power.")
            if abs(left) > 1e6 and right > 6:
                raise OverflowError("Power operation result would be too large.")

        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ZeroDivisionError("Division by zero is not allowed.")

        result = float(op_fn(left, right))
        if not math.isfinite(result) or abs(result) > MAX_ABS_VALUE:
            raise OverflowError("Calculation result is non-finite or exceeds safe limit.")
        return result

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_FUNCTIONS:
            func_name = node.func.id if isinstance(node.func, ast.Name) else type(node.func).__name__
            raise ValueError(f"Function '{func_name}' is not allowed.")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in calculator functions.")
        args = [_safe_eval_node(arg) for arg in node.args]
        func = _SAFE_FUNCTIONS[node.func.id]
        if node.func.id == "round" and len(args) == 2:
            result = float(func(args[0], int(args[1])))
        else:
            result = float(func(*args))
        if not math.isfinite(result) or abs(result) > MAX_ABS_VALUE:
            raise OverflowError("Function result is non-finite or exceeds safe limit.")
        return result

    raise ValueError(f"Unsupported syntax element: {type(node).__name__}")


def _format_number(value: float) -> str:
    if value == int(value):
        return f"{int(value):,}"
    return f"{round(value, 6):,.6f}".rstrip("0").rstrip(".")


def safe_calculate(expression: str) -> dict[str, Any]:
    """Validate and safely evaluate a mathematical expression."""
    parsed_input = CalculatorInput(expression=expression)
    normalized = _normalize_expression(parsed_input.expression)

    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid mathematical syntax in '{parsed_input.expression}': {exc.msg}") from exc

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > MAX_AST_NODES:
        raise ValueError(f"Expression is too complex ({node_count} nodes; max {MAX_AST_NODES}).")

    value = _safe_eval_node(tree)
    # Clean up floating-point noise like 441.00000000000006 -> 441.0
    rounded = round(value, 10)
    numeric: int | float = int(rounded) if rounded == int(rounded) else rounded

    return {
        "expression": parsed_input.expression,
        "normalized_expression": normalized,
        "result": numeric,
        "formatted": _format_number(float(numeric)),
    }
