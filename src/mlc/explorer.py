"""Single-model scenarios and linked sweeps. Display code never optimizes a model."""

from __future__ import annotations

import math
from collections.abc import Callable
from copy import copy
from dataclasses import dataclass, replace
from itertools import pairwise

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import logsumexp

from mlc.decisions import ScenarioConfig, _choice, feasible_catalog, selection_scores
from mlc.explorer_sources import BETA, Catalogue
from mlc.frontier import _ces_scores
from mlc.lambda_paths import upper_envelope

RESIDUAL = 1e-8
THEORY_LIMITS = {"a": (0.01, 0.99), "b": (1.1, 8.0), "c0": (0.1, 3.0), "d": (0.1, 0.9)}


@dataclass(frozen=True)
class Scenario:
    lam: float = 1.1
    budget: float = 1.0
    floors: tuple[float, ...] = (0.1, 0.1)
    weights: tuple[float, ...] = BETA
    supplied: bool = False
    pin: str | None = None
    rule: str | None = None
    hull: bool = False
    a: float = 0.5
    b: float = 2.5
    c0: float = 1.0
    d: float = 0.3

    def validate(self, data: Catalogue):
        if not np.isfinite([self.lam, self.budget]).all() or min(self.lam, self.budget) < 0:
            raise ValueError("Cost sensitivity and budget must be finite and nonnegative.")
        if len(self.floors) != len(data.capabilities) or not all(0 <= f <= 1 for f in self.floors):
            raise ValueError("Give each capability a floor between 0 and 1.")
        n = len(data.contexts if self.supplied or data.domain else data.capabilities)
        if (
            not n
            or len(self.weights) != n
            or not all(0 <= w <= 1 for w in self.weights)
            or abs(sum(self.weights) - 1) > 1e-12
        ):
            raise ValueError("Use one nonnegative weight per component, summing to one.")
        if data.source == "synthetic":
            if min(self.weights) <= 0 or self.budget > 1:
                raise ValueError("The power model requires positive utility weights and B ≤ 1.")
            for key, (lo, hi) in THEORY_LIMITS.items():
                if not lo <= getattr(self, key) <= hi:
                    raise ValueError(f"Use {key} between {lo} and {hi}.")
        if self.hull and not data.domain:
            raise ValueError("The joint hull restriction is only available for HealthBench.")
        if self.rule and (
            self.pin is not None
            or not data.domain
            or self.rule not in ("benchmark_rank", "benchmark_per_cost")
        ):
            raise ValueError("Choose one comparison supported by the catalogue.")


@dataclass(frozen=True)
class Sweep:
    axis: str
    low: float
    high: float
    count: int
    focus: int = 0

    def at(self, s: Scenario, x: float) -> Scenario:
        if self.axis == "weight":
            return replace(s, weights=redistribute(s.weights, self.focus, x))
        if self.axis.startswith("R"):
            floors = list(s.floors)
            floors[int(self.axis[1:]) - 1] = x
            return replace(s, floors=tuple(floors))
        return replace(s, **{self.axis: x})


def redistribute(weights: tuple[float, ...], focus: int, x: float) -> tuple[float, ...]:
    """Keep the other shares proportional. Use equal shares if all were zero."""
    rest = sum(v for j, v in enumerate(weights) if j != focus)
    return tuple(
        x if i == focus else (1 - x) * (w / rest if rest else 1 / (len(weights) - 1))
        for i, w in enumerate(weights)
    )


@dataclass(frozen=True)
class Solution:
    model_id: str
    capabilities: tuple[float, ...]
    cost: float
    utility: float
    value: float


@dataclass(frozen=True)
class Result:
    x: float
    scenario: Scenario
    eligible: int
    best: Solution | None
    ties: tuple[str, ...]
    baseline: Solution | None
    ideal: Solution | None
    status: str
    binding: tuple[str, ...] = ()
    outside: tuple[str, ...] = ()
    detail: str = ""

    @property
    def catalog_gap(self):
        if self.best and self.ideal and not self.outside:
            return self.ideal.value - self.best.value

    @property
    def rule_gap(self):
        if self.best and self.baseline:
            return self.best.value - self.baseline.value

    @property
    def total_gap(self):
        if self.catalog_gap is not None and self.baseline:
            return self.ideal.value - self.baseline.value


def score_table(data: Catalogue, s: Scenario) -> pd.DataFrame:
    s.validate(data)
    frame = data.models.copy()
    frame["utility"] = data.utilities(s.weights, s.supplied)
    frame["value"] = frame.utility - s.lam * frame.cost
    if not np.isfinite(frame[["utility", "value"]]).all().all():
        raise ValueError("The value calculation overflowed. Check cost and utility units.")
    config = ScenarioConfig(
        "explorer", s.lam, dict(zip(data.capabilities, s.floors, strict=True)), s.budget
    )
    frame["eligible"] = frame.index.isin(feasible_catalog(frame, config, "cost").index)
    return frame


def inspect_catalogue(data: Catalogue, s: Scenario) -> pd.DataFrame:
    frame = score_table(data, s)
    failures = [[] for _ in frame.index]
    for label, mask in [("budget", frame.cost > s.budget + 1e-12)] + [
        (f"R{i + 1}", frame[c] < s.floors[i]) for i, c in enumerate(data.capabilities)
    ]:
        for i in np.flatnonzero(mask):
            failures[i].append(label)
    frame["eligibility"] = [", ".join(items) or "Eligible" for items in failures]
    return frame.sort_values(
        ["eligible", "value", "cost", "model_id"], ascending=[False, False, True, True]
    )


def frontier_profile(data: Catalogue, s: Scenario):
    """Price, tier level and cost envelope on the reference catalogue's scale."""
    if data.domain:
        d = data.domain
        prices = d.blocks.tier_cost.to_numpy()
        return prices, d.blocks.lambda_t.to_numpy(), prices, d.level(prices)
    if data.source != "synthetic":
        raise ValueError("A validated frontier is required.")
    prices = np.sort(data.models.cost.unique())
    grid = np.unique(np.r_[np.linspace(0, 1, 201) ** 3 * prices.max() * 1.1, prices])
    return prices, s.c0 * prices**s.d, grid, s.c0 * grid**s.d


def frontier_contour(data: Catalogue, s: Scenario, level: float) -> np.ndarray:
    """CES boundary within the unit square, before any target constraints."""
    if data.domain:
        a, b = data.domain.a, data.domain.b
    elif data.source == "synthetic":
        a, b = (s.a, 1 - s.a), s.b
    else:
        raise ValueError("A validated frontier is required.")
    if level >= 1:
        # The entire square is feasible. Only the top right corner is efficient.
        return np.ones((1, 2))

    def other(i, x):
        return np.clip((level**b - a[i] * x**b) / a[1 - i], 0, 1) ** (1 / b)

    # Switch coordinates on the diagonal to sample even near vertical tangents.
    x = np.linspace(other(1, 1), level, 101)
    y = np.linspace(level, other(0, 1), 101)[1:]
    return np.vstack((np.column_stack((x, other(0, x))), np.column_stack((other(1, y), y))))


def power_target(s: Scenario, frontier_weights=None) -> tuple[np.ndarray, float] | None:
    """Theorem 1, generalizing three-panel-theory/generate_curves.py to editable inputs.

    Solve in log space so zero floors and small spending do not underflow the multiplier
    equation. With lambda zero, choose the minimum cost attaining maximum utility.
    """
    a = np.array([s.a, 1 - s.a] if frontier_weights is None else frontier_weights)
    floors = np.array(s.floors)
    level = s.c0 * s.budget**s.d
    needed = _ces_scores(floors[None, :], a, s.b)[0]
    if needed > level + 1e-14:
        return None
    if abs(needed - level) <= 1e-14:
        return floors, s.budget

    log_floor = np.full(len(floors), -np.inf)
    np.log(floors, where=floors > 0, out=log_floor)
    log_ratio = np.log(s.weights) - np.log(a * s.b)
    bd = s.b * s.d

    def path(u):
        log_x = np.clip((log_ratio - u) / (s.b - 1), log_floor, 0)
        log_c = (logsumexp(s.b * log_x, b=a) / s.b - math.log(s.c0)) / s.d
        log_h = u + s.b * math.log(s.c0) + math.log(bd) + (bd - 1) * log_c
        return np.exp(log_x), log_c, log_h

    # A zero penalty starts at both ceilings. Otherwise solve H(mu) = lambda.
    u = -60 if s.lam == 0 else brentq(lambda t: path(t)[2] - math.log(s.lam), -1000, 1000)
    x, log_c, _ = path(u)
    if log_c > math.log(s.budget):
        u = brentq(lambda t: path(t)[1] - math.log(s.budget), u, 1000)
        return path(u)[0], s.budget
    return x, math.exp(log_c)


def _target(data: Catalogue, s: Scenario, eligible: pd.DataFrame):
    """Check the common domain before allowing a bound. Keep solver failures separate."""
    domain = data.domain
    if data.source == "upload":
        return None, "unavailable", (), (), "A validated frontier is required."
    coords = eligible[list(data.capabilities)].to_numpy()
    costs = eligible.cost.to_numpy()
    if domain:
        inside = domain.fx(coords) <= domain.level(costs) + RESIDUAL
        for i, (profile, cost) in enumerate(zip(coords, costs, strict=True)):
            lo, hi = domain.ranges(cost)
            inside[i] &= (
                domain.cmin - RESIDUAL <= cost <= domain.cmax + RESIDUAL
                and np.all(profile >= lo - RESIDUAL)
                and np.all(profile <= hi + RESIDUAL)
            )
        # The reference catalogue constitutes the vertices/input points of the joint hull.
    else:
        a = np.array([s.a, 1 - s.a])
        inside = _ces_scores(coords, a, s.b) <= s.c0 * costs**s.d + RESIDUAL
    outside = tuple(eligible.model_id[~inside])
    if domain:
        if s.budget < domain.cmin - 1e-12:
            return None, "infeasible", (), outside, "Budget below the cheapest tier."
        if domain.fx(s.floors) > domain.level(min(s.budget, domain.cmax)) + RESIDUAL:
            return None, "infeasible", (), outside, "Floors exceed the cost envelope."
        # Give this call its own mixture without changing a shared fit.
        fit = copy(domain)
        fit.weights = {
            **domain.weights,
            "explorer": dict(zip(data.contexts, s.weights, strict=True)),
        }
        raw = fit.solve_tier(
            "ALL_explorer",
            s.lam,
            s.floors,
            s.budget,
            mode="interpolated",
            joint_hull=s.hull,
            independent=True,
        )
        if not raw["solver_successes"] or raw["max_constraint_violation"] > RESIDUAL:
            raise RuntimeError("Target failed the solver or constraint checks.")
        x = np.array([raw["C1"], raw["C2"]])
        cost, utility = raw["cost"], raw["utility"]
        lo, hi = domain.ranges(cost)
        residuals = {
            "envelope": domain.level(cost) - domain.fx(x),
            "minimum tier cost": cost - domain.cmin,
            "maximum tier cost": domain.cmax - cost,
        }
        for i in range(2):
            residuals[f"C{i + 1} tier minimum"] = x[i] - lo[i]
            residuals[f"C{i + 1} tier maximum"] = hi[i] - x[i]
        if s.hull:
            if not raw["hull_membership_verified"]:
                raise RuntimeError("Joint hull membership unresolved.")
            eq = domain.hull
            residuals["joint hull"] = -np.max(eq[:, :3] @ np.r_[x, cost / domain.cmax] + eq[:, 3])
    else:
        target = power_target(s)
        if target is None:
            return None, "infeasible", (), outside, "Floors exceed the frontier at this budget."
        x, cost = target
        utility = x @ s.weights
        residuals = {"frontier": s.c0 * cost**s.d - _ces_scores(x[None, :], a, s.b)[0]}
    residuals["budget"] = s.budget - cost
    for i, v in enumerate(x):
        residuals[f"R{i + 1}"] = v - s.floors[i]
        residuals[f"C{i + 1} ceiling"] = 1 - v
    if (
        not np.isfinite([*residuals.values(), utility, cost]).all()
        or min(residuals.values()) < -RESIDUAL
    ):
        raise RuntimeError("Target residuals exceed tolerance.")
    bound = tuple(name for name, slack in residuals.items() if abs(slack) <= RESIDUAL)
    sol = Solution(
        "Ideal", tuple(map(float, x)), float(cost), float(utility), float(utility - s.lam * cost)
    )
    if not outside and not eligible.empty and sol.value < eligible.value.max() - RESIDUAL:
        raise RuntimeError("Target fell below a feasible catalogue value.")
    return sol, "solved", bound, outside, ""


def evaluate(data: Catalogue, s: Scenario, x: float) -> Result:
    frame = score_table(data, s)
    eligible = frame.loc[frame.eligible].copy()
    best = baseline = None
    ties = ()
    if len(eligible):

        def solution(model):
            row = eligible.loc[eligible.model_id == model].iloc[0]
            return Solution(
                model,
                tuple(float(row[c]) for c in data.capabilities),
                float(row.cost),
                float(row.utility),
                float(row.value),
            )

        # At analytical intersections allow floating-point roundoff before cost/ID tie-breaking.
        vmax = eligible.value.max()
        tol = 8 * np.finfo(float).eps * max(1.0, abs(vmax))
        tied = eligible.loc[eligible.value >= vmax - tol].assign(score=vmax)
        best = solution(_choice(tied, "score", "cost"))
        ties = tuple(sorted(set(tied.model_id) - {best.model_id}))
        if s.pin in eligible.model_id.values:
            baseline = solution(s.pin)
        if s.rule:
            eligible["score"] = selection_scores(eligible.benchmark, eligible.cost, s.rule, s.lam)
            baseline = solution(_choice(eligible, "score", "cost"))
    try:
        target = _target(data, s, eligible)
    except (RuntimeError, ValueError, AssertionError, ArithmeticError) as error:
        target = (None, "unresolved", (), (), str(error) or type(error).__name__)
    return Result(x, s, len(eligible), best, ties, baseline, *target)


def sweep_grid(data: Catalogue, s: Scenario, sweep: Sweep) -> list[float]:
    """Add exact catalogue events to the display grid, including narrow winning intervals."""
    if (
        not 2 <= sweep.count <= 401
        or not 0 <= sweep.low < sweep.high
        or not np.isfinite(sweep.high)
    ):
        raise ValueError("Use 2–401 points and a finite maximum above the nonnegative minimum.")
    axes = {"budget", "lam", *(f"R{i + 1}" for i in range(len(s.floors)))}
    if data.source == "synthetic":
        axes.update(THEORY_LIMITS)
    if len(s.weights) > 1 and 0 <= sweep.focus < len(s.weights):
        axes.add("weight")
    if sweep.axis not in axes:
        raise ValueError("This sweep is unavailable for the selected catalogue.")
    for endpoint in (sweep.low, sweep.high):
        sweep.at(s, endpoint).validate(data)
    events = []
    if sweep.axis == "budget":
        events = data.models.cost.unique()
    elif sweep.axis.startswith("R"):
        col = data.capabilities[int(sweep.axis[1:]) - 1]
        events = data.models[col].unique()
    elif sweep.axis in ("lam", "weight"):
        eligible = score_table(data, s).query("eligible").sort_values(["cost", "model_id"])
        if not eligible.empty:
            intercept = eligible.utility.to_numpy()
            slope_cost = eligible.cost.to_numpy()
            if sweep.axis == "weight":
                # The objective is affine in the independent share, with fixed ratios elsewhere.
                def net(w):
                    weights = sweep.at(s, w).weights
                    u = data.utilities(weights, s.supplied)[eligible.index]
                    return u - s.lam * eligible.cost.to_numpy()

                intercept = net(0)
                slope_cost = intercept - net(1)
            intervals = upper_envelope(intercept, slope_cost, sweep.high)
            events = [left for left, _, _ in intervals]
    grid = set(map(float, np.linspace(sweep.low, sweep.high, sweep.count)))
    grid.update(float(v) for v in events if sweep.low < v < sweep.high)
    if sweep.axis == "weight":
        # An intermediate winner can lose both endpoint ties on cost. Give every
        # such interval an interior observation, even at minimum resolution.
        xs = sorted(grid)
        boundaries = set(events) | {sweep.low, sweep.high}
        grid.update((a + b) / 2 for a, b in pairwise(xs) if a in boundaries and b in boundaries)
    return sorted(grid)


def run_sweep(
    data: Catalogue,
    s: Scenario,
    sweep: Sweep,
    solve: Callable = evaluate,
    progress: Callable | None = None,
) -> list[Result]:
    grid = sweep_grid(data, s, sweep)
    rows = []
    for i, x in enumerate(grid):
        rows.append(solve(data, sweep.at(s, x), x))
        if progress:
            progress(i + 1, len(grid))
    return rows


def export_frame(rows: list[Result]) -> pd.DataFrame:
    def record(r):
        row = dict(
            x=r.x,
            cost_sensitivity=r.scenario.lam,
            budget=r.scenario.budget,
            eligible_count=r.eligible,
            tied_alternatives=" | ".join(r.ties),
            target_status=r.status,
            detail=r.detail,
            binding=" | ".join(r.binding),
            outside_frontier=" | ".join(r.outside),
            catalog_regret=r.catalog_gap,
            rule_regret=r.rule_gap,
            total_regret=r.total_gap,
        )
        for label, items in [("R", r.scenario.floors), ("weight_", r.scenario.weights)]:
            row.update({f"{label}{i + 1}": v for i, v in enumerate(items)})
        for label in ("ideal", "best", "baseline"):
            sol = getattr(r, label)
            row[label + "_feasible"] = (
                True
                if sol
                else (
                    False
                    if label == "best"
                    or (label == "ideal" and r.status == "infeasible")
                    or (label == "baseline" and (r.scenario.pin or r.scenario.rule))
                    else None
                )
            )
            if sol:
                for key in ("model_id", "cost", "utility", "value"):
                    row[f"{label}_{key}"] = getattr(sol, key)
                for i, v in enumerate(sol.capabilities):
                    row[f"{label}_C{i + 1}"] = v
        return row

    return pd.DataFrame(map(record, rows))
