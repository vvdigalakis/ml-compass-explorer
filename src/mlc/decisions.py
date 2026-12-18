"""Explorer subset of mlc.decisions."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ScenarioConfig:
    """External decision inputs; no scientific scenario values are implicit."""

    name: str
    cost_sensitivity: float
    compliance_floors: Mapping[str, float] = field(default_factory=dict)
    budget_cap: float | None = None
    context_weights: Mapping[str, float] | None = None

    @classmethod
    def from_json(cls, path: Path | str) -> ScenarioConfig:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_mapping(value)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> ScenarioConfig:
        allowed = {
            "name",
            "cost_sensitivity",
            "compliance_floors",
            "budget_cap",
            "context_weights",
        }
        unknown = sorted(set(value) - allowed)
        if unknown:
            raise ValueError(f"Unknown scenario fields: {unknown}")
        missing = sorted({"name", "cost_sensitivity"} - set(value))
        if missing:
            raise ValueError(f"Missing scenario fields: {missing}")
        return cls(
            name=str(value["name"]),
            cost_sensitivity=float(value["cost_sensitivity"]),
            compliance_floors={
                str(key): float(item) for key, item in value.get("compliance_floors", {}).items()
            },
            budget_cap=(None if value.get("budget_cap") is None else float(value["budget_cap"])),
            context_weights=(
                None
                if value.get("context_weights") is None
                else {str(key): float(item) for key, item in value["context_weights"].items()}
            ),
        )


def selection_scores(predicted, cost, method: str, cost_weight: float = 0.0):
    """Selection scores only; evaluate every rule in outcome-minus-cost units."""
    if method == "benchmark_per_cost":
        if not np.isfinite(cost).all() or np.any(np.asarray(cost) <= 0):
            raise ValueError("Benchmark per cost requires finite strictly positive costs.")
        return predicted / cost
    if method == "benchmark_rank":
        return predicted
    return predicted - cost_weight * cost


def approved_scenarios(
    setting: str,
    *,
    low: float,
    high: float,
    budget: float,
    floor: float = 0.5,
    factors: tuple[str, ...] = ("C1", "C2"),
) -> tuple[ScenarioConfig, ...]:
    """Five scenarios plus the other-factor and joint S3 requirements."""
    if setting not in {"prism", "healthbench"}:
        raise ValueError("Unknown setting.")
    if not 0 < low < high or not np.isfinite([low, high, budget, floor]).all() or budget <= 0:
        raise ValueError("Require finite 0 < low < high, a positive budget and finite floor.")
    if not factors or factors[0] != "C1":
        raise ValueError("Primary factors must start with the benchmark-anchored C1.")
    benchmark = "C1"
    primary = (
        ScenarioConfig("S0", 0.0),
        ScenarioConfig("S1", low),
        ScenarioConfig("S2", high),
        ScenarioConfig("S3", high, {benchmark: floor}),
        ScenarioConfig("S4", high, {benchmark: floor}, budget),
    )
    if len(factors) == 1:
        return primary  # No nonexistent second capability requirement is invented.
    return primary + (
        ScenarioConfig("S3_other", high, {factor: floor for factor in factors[1:]}),
        ScenarioConfig("S3_both", high, {factor: floor for factor in factors}),
    )


def feasible_catalog(
    cells: pd.DataFrame, scenario: ScenarioConfig, cost_col: str = "reference_cost"
) -> pd.DataFrame:
    feasible = cells.copy()
    for factor, floor in scenario.compliance_floors.items():
        if factor not in feasible:
            raise ValueError(f"Capability requirement {factor} is absent from the catalog.")
        feasible = feasible.loc[feasible[factor].ge(floor)]
    if scenario.budget_cap is not None:
        feasible = feasible.loc[feasible[cost_col].le(scenario.budget_cap + 1e-12)]
    return feasible


def _choice(frame: pd.DataFrame, score: str, cost: str) -> str:
    finite = frame.loc[np.isfinite(frame[score])]
    if finite.empty:
        raise ValueError("No available prediction for this choice.")
    return str(
        finite.sort_values(
            [score, cost, "model_id"], ascending=[False, True, True], kind="stable"
        ).iloc[0]["model_id"]
    )
