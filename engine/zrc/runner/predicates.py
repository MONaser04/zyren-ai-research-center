"""Deterministic pre-registered falsification predicate evaluator (anti-confirmation-bias)."""

from __future__ import annotations

import math
from typing import Any, Optional

from pydantic import BaseModel, Field


ALLOWED_OPS = {"<=", "<", ">=", ">", "==", "!=", "between"}


class PredicateSpec(BaseModel):
    metric: str
    op: str = "<="
    threshold: float
    upper_threshold: Optional[float] = None
    min_seeds: int = Field(default=1, ge=1)


def evaluate_predicate(
    spec: PredicateSpec,
    metrics: dict[str, Any],
    seeds_evaluated: int = 1,
    invariants_passed: bool = True,
) -> dict[str, Any]:
    """
    Deterministically compute SUPPORTED | FALSIFIED | INCONCLUSIVE.
    LLMs are never allowed to self-declare SUPPORTED; only this function computes verdicts.
    """
    if spec.op not in ALLOWED_OPS:
        raise ValueError(f"Unsupported predicate operator: {spec.op}")

    result: dict[str, Any] = {
        "metric": spec.metric,
        "op": spec.op,
        "threshold": spec.threshold,
        "min_seeds": spec.min_seeds,
        "seeds_evaluated": seeds_evaluated,
        "invariants_passed": invariants_passed,
    }
    if spec.upper_threshold is not None:
        result["upper_threshold"] = spec.upper_threshold

    if not invariants_passed:
        result["verdict"] = "FALSIFIED"
        result["reason"] = "Physical/domain invariants failed."
        return result

    if spec.metric not in metrics:
        result["verdict"] = "INCONCLUSIVE"
        result["reason"] = f"Metric '{spec.metric}' missing from evaluator output."
        return result

    val = metrics[spec.metric]
    try:
        num = float(val)
    except (TypeError, ValueError):
        result["verdict"] = "INCONCLUSIVE"
        result["reason"] = f"Metric '{spec.metric}' is non-numeric: {val!r}"
        return result

    if math.isnan(num) or math.isinf(num):
        result["verdict"] = "FALSIFIED"
        result["reason"] = f"Metric '{spec.metric}' is NaN/Inf."
        return result

    result["observed"] = num

    if seeds_evaluated < spec.min_seeds:
        result["verdict"] = "INCONCLUSIVE"
        result["reason"] = f"Evaluated {seeds_evaluated} seeds < required min_seeds={spec.min_seeds}."
        return result

    passed = False
    if spec.op == "<=":
        passed = num <= spec.threshold
    elif spec.op == "<":
        passed = num < spec.threshold
    elif spec.op == ">=":
        passed = num >= spec.threshold
    elif spec.op == ">":
        passed = num > spec.threshold
    elif spec.op == "==":
        passed = abs(num - spec.threshold) <= 1e-9
    elif spec.op == "!=":
        passed = abs(num - spec.threshold) > 1e-9
    elif spec.op == "between":
        if spec.upper_threshold is None:
            raise ValueError("upper_threshold is required for 'between' operator")
        passed = spec.threshold <= num <= spec.upper_threshold

    result["verdict"] = "SUPPORTED" if passed else "FALSIFIED"
    result["reason"] = "Predicate satisfied." if passed else "Predicate threshold violated."
    return result
