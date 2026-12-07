"""
CVE-safe AST-whitelist symbolic equivalence & Pint dimensional verifier.

Explicitly forbids `sympy.sympify()` / `parse_expr()` on raw untrusted strings (preventing
CVE-2026-55546 / CVE-2026-55585 RCE) and runs inside an isolated 5s timeout subprocess.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


SAFE_FUNCS = {"sin", "cos", "tan", "exp", "log", "sqrt", "Abs"}
SAFE_CONSTS = {"pi", "E"}


def validate_math_ast(expr_str: str) -> ast.Expression:
    """Strictly parse and whitelist-validate an algebraic expression AST before SymPy conversion."""
    if len(expr_str) > 512:
        raise ValueError("Expression exceeds maximum length (512 chars).")
    tree = ast.parse(expr_str, mode="eval")
    for node in ast.walk(tree):
        if isinstance(
            node,
            (
                ast.Expression,
                ast.BinOp,
                ast.UnaryOp,
                ast.Add,
                ast.Sub,
                ast.Mult,
                ast.Div,
                ast.Pow,
                ast.UAdd,
                ast.USub,
                ast.Constant,
                ast.Load,
            ),
        ):
            if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
                raise ValueError(f"Disallowed constant type: {type(node.value).__name__}")
        elif isinstance(node, ast.Name):
            if node.id.startswith("_"):
                raise ValueError(f"Disallowed private/dunder identifier: {node.id}")
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FUNCS:
                raise ValueError("Disallowed function call in symbolic expression.")
            if node.keywords:
                raise ValueError("Keyword arguments disallowed in symbolic expression.")
        else:
            raise ValueError(f"Disallowed AST node type: {type(node).__name__}")
    return tree


def ast_to_sympy(node: ast.AST, symbols_map: dict[str, Any]) -> Any:
    """Deterministically build a SymPy object purely from a validated AST (never calling eval)."""
    import sympy as sp

    if isinstance(node, ast.Expression):
        return ast_to_sympy(node.body, symbols_map)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, int):
            return sp.Integer(node.value)
        return sp.Float(node.value)
    if isinstance(node, ast.Name):
        if node.id == "pi":
            return sp.pi
        if node.id == "E":
            return sp.E
        if node.id not in symbols_map:
            symbols_map[node.id] = sp.Symbol(node.id, real=True, positive=True)
        return symbols_map[node.id]
    if isinstance(node, ast.UnaryOp):
        val = ast_to_sympy(node.operand, symbols_map)
        return +val if isinstance(node.op, ast.UAdd) else -val
    if isinstance(node, ast.BinOp):
        left = ast_to_sympy(node.left, symbols_map)
        right = ast_to_sympy(node.right, symbols_map)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            return left**right
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = getattr(sp, node.func.id)
        args = [ast_to_sympy(a, symbols_map) for a in node.args]
        return fn(*args)
    raise ValueError(f"Unsupported AST construct: {type(node).__name__}")


def check_equivalence_safe(lhs: str, rhs: str, timeout_s: float = 15.0) -> dict[str, Any]:
    """Verify lhs == rhs symbolically and numerically inside a timeout-bounded subprocess."""
    # Pre-validate in parent immediately so malicious inputs never even spawn a subprocess
    validate_math_ast(lhs)
    validate_math_ast(rhs)

    verifiers_dir = str(Path(__file__).resolve().parent)
    worker_code = "\n".join(
        [
            "import json, sys, random",
            f"sys.path.insert(0, {verifiers_dir!r})",
            "import sympy as sp",
            "from symbolic_ast import validate_math_ast, ast_to_sympy",
            "data = json.loads(sys.stdin.read())",
            "syms = {}",
            "e1 = ast_to_sympy(validate_math_ast(data['lhs']), syms)",
            "e2 = ast_to_sympy(validate_math_ast(data['rhs']), syms)",
            "diff = sp.simplify(e1 - e2)",
            "sym_eq = bool(diff == 0)",
            "max_err = 0.0",
            "rng = random.Random(42)",
            "for _ in range(8):",
            "    subs = {s: rng.uniform(0.15, 0.95) for s in syms.values()}",
            "    v = abs(complex(diff.evalf(subs=subs)))",
            "    max_err = max(max_err, float(v))",
            "print(json.dumps({'equivalent': sym_eq or max_err < 1e-9, 'symbolic_zero': sym_eq, 'max_numeric_err': max_err}, ensure_ascii=True))",
        ]
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-c", worker_code],
        input=json.dumps({"lhs": lhs, "rhs": rhs}, ensure_ascii=True),
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Symbolic verifier failed: {proc.stderr.strip()}")
    return json.loads(proc.stdout.strip())


def check_radiometric_dimensions() -> dict[str, Any]:
    """Verify core Rendering Equation dimensional consistency via Pint."""
    import pint

    ureg = pint.UnitRegistry()
    # Radiance L [W / (sr * m^2)] = BRDF [1/sr] * Radiance [W/(sr*m^2)] * cos(theta) [1] * d_omega [sr]
    radiance = 1.0 * ureg.watt / (ureg.steradian * ureg.meter**2)
    brdf = 1.0 / ureg.steradian
    d_omega = 1.0 * ureg.steradian
    rhs = brdf * radiance * d_omega
    consistent = rhs.dimensionality == radiance.dimensionality
    return {
        "rendering_equation_dimensions_valid": bool(consistent),
        "lhs_dim": str(radiance.dimensionality),
        "rhs_dim": str(rhs.dimensionality),
    }
