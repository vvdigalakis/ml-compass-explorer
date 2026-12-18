"""Current two-capability target domain, loaded from an explicit fitted run.

This maintained implementation preserves the September 23 solver calculations.
Original producers remain frozen as scientific provenance. Importing this module
never reads datasets, creates models, optimizes targets, or writes files.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import differential_evolution, minimize
from scipy.spatial import ConvexHull
from scipy.special import expit


class CapabilityCostDomain:
    def __init__(self, setting, structural_root):
        self.input_hashes = {}

        def tracked(path):
            self.input_hashes[str(path.relative_to(Path(structural_root)))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            return path

        self.setting = setting
        p = Path(structural_root) / setting
        self.p = json.loads(tracked(p / "frontier.json").read_text())["parameters"]
        if len(self.p["a"]) != 2:
            raise ValueError("The current target illustration requires exactly two capabilities.")
        self.cat = pd.read_parquet(tracked(p / "frontier_assignments.parquet"))
        self.slopes = pd.read_csv(tracked(p / "context_slopes.csv")).set_index("context")
        coef = pd.read_csv(tracked(p / "utility_coefficients.csv")).set_index("feature").coefficient
        self.alpha = np.array(
            [coef["intercept"] + coef.get("context=" + c, 0) for c in self.slopes.index]
        )
        self.beta = self.slopes[["C1", "C2"]].to_numpy()
        self.weights = json.loads(tracked(p / "variants/primary/weights.json").read_text())
        self.sc = json.loads(tracked(p / "scenarios.json").read_text())
        self.scale = self.sc["cost_scale_usd"] * 10000
        self.a = np.array(self.p["a"])
        self.b = self.p["b"]
        self.cmin = float(self.cat.tier_cost.min())
        self.cmax = float(self.cat.tier_cost.max())
        self.blocks = self.cat.groupby("tier")[["tier_cost", "lambda_t"]].first()
        nodes = []
        for point in self.blocks.itertuples(index=False, name=None):
            nodes.append(point)
            while len(nodes) >= 3:
                a, b, c = nodes[-3:]
                if (b[1] - a[1]) / (b[0] - a[0]) < (c[1] - b[1]) / (c[0] - b[0]):
                    nodes.pop(-2)
                else:
                    break
        self.nodes = np.array(nodes)
        self.sl = np.diff(self.nodes[:, 1]) / np.diff(self.nodes[:, 0])
        self.ic = self.nodes[:-1, 1] - self.sl * self.nodes[:-1, 0]
        assert np.all(self.sl > 0) and np.all(np.diff(self.sl) <= 1e-10)
        cs = np.linspace(self.cmin, self.cmax, 10001)
        assert np.max(self.level(cs) - self.power(cs)) < 1e-09
        assert (
            np.max(
                self.fx(self.cat[["C1", "C2"]].to_numpy())
                - self.level(self.cat.tier_cost.to_numpy())
            )
            < 1e-09
        )

    def fx(self, x):
        return np.sum(self.a * np.asarray(x) ** self.b, axis=-1) ** (1 / self.b)

    def level(self, c):
        return np.min(np.asarray(c)[..., None] * self.sl + self.ic, axis=-1)

    def power(self, c):
        return self.p["c0"] * np.asarray(c) ** self.p["d"]

    def cost(self, x):
        return float(max(self.cmin, np.max((self.fx(x) - self.ic) / self.sl)))

    def powercost(self, x):
        return float(max(self.cmin, (self.fx(x) / self.p["c0"]) ** (1 / self.p["d"])))

    def weight(self, context):
        if context.startswith("ALL_"):
            if context[4:] not in self.weights:
                raise ValueError(f"Unknown deployment weighting: {context}")
            return np.array([self.weights[context[4:]][c] for c in self.slopes.index])
        if context not in self.slopes.index:
            raise ValueError(f"Unknown deployment context: {context}")
        return (self.slopes.index == context).astype(float)

    def utility(self, x, w):
        return float(w @ expit(self.alpha + self.beta @ x))

    def grad(self, x, w):
        u = expit(self.alpha + self.beta @ x)
        return w * u * (1 - u) @ self.beta


class TierDomain(CapabilityCostDomain):
    def __init__(self, setting, structural_root):
        super().__init__(setting, structural_root)
        if len(self.a) != 2:
            raise ValueError("The current target illustration requires exactly two capabilities.")
        g = self.cat.groupby("tier_cost", sort=True)
        self.prices = np.array(sorted(g.groups))
        self.lo = g[["C1", "C2"]].min().to_numpy()
        self.hi = g[["C1", "C2"]].max().to_numpy()
        self.profiles = self.cat[["C1", "C2", "tier_cost"]].to_numpy(copy=True)
        self.profiles[:, -1] /= self.cmax
        self.hull = ConvexHull(self.profiles).equations

    def ranges(self, c):
        return np.array([np.interp(c, self.prices, self.lo[:, i]) for i in range(2)]), np.array(
            [np.interp(c, self.prices, self.hi[:, i]) for i in range(2)]
        )

    def solve_tier(
        self,
        context,
        lam,
        floors=(0.0, 0.0),
        budget=None,
        *,
        mode,
        joint_hull=False,
        independent=True,
    ):
        if mode not in ["interpolated", "discrete"]:
            raise ValueError("Choose interpolated or discrete tier ranges explicitly.")
        floor = np.array(floors, float)
        if not np.isfinite(lam) or lam < 0:
            raise ValueError("Cost sensitivity must be finite and nonnegative.")
        if floor.shape != (2,) or not np.isfinite(floor).all() or np.any((floor < 0) | (floor > 1)):
            raise ValueError("Provide two finite capability floors between zero and one.")
        if budget is not None and (not np.isfinite(budget) or budget <= 0):
            raise ValueError("Budget must be finite and positive.")
        w = self.weight(context)
        cap = self.cmax if budget is None else min(self.cmax, float(budget))
        eq = self.hull if joint_hull else np.zeros((0, 4))
        solutions = []
        diags = []
        if cap < self.cmin - 1e-12:
            raise ValueError("Budget below observed minimum cost.")
        nearest = float(self.prices[np.argmin(abs(self.prices - cap))])
        if abs(nearest - cap) < 1e-12:
            cap = nearest
        eligible = self.cat[
            (self.cat.C1 >= floor[0] - 1e-12)
            & (self.cat.C2 >= floor[1] - 1e-12)
            & (self.cat.tier_cost <= cap + 1e-12)
        ].copy()
        eligible["v"] = [
            self.utility(x, w) - lam * c
            for x, c in zip(eligible[["C1", "C2"]].to_numpy(), eligible.tier_cost, strict=True)
        ]
        bestcat = (
            eligible.sort_values(
                ["v", "tier_cost", "model_id"], ascending=[False, True, True]
            ).iloc[0]
            if len(eligible)
            else None
        )

        def val(z):
            return self.utility(z[:2], w) - lam * self.cmax * z[2]

        def jac(z):
            return np.r_[-self.grad(z[:2], w), lam * self.cmax]

        def actual_constraints(z):
            c = z[2] * self.cmax
            l, h = self.ranges(c)
            return np.r_[
                z[:2] - np.maximum(l, floor),
                h - z[:2],
                self.level(c) - self.fx(z[:2]),
                -(eq[:, :3] @ z + eq[:, 3]),
            ]

        def accept(z):
            z = np.asarray(z, float)
            if (
                np.isfinite(z).all()
                and z[2] >= self.cmin / self.cmax - 1e-10
                and z[2] <= cap / self.cmax + 1e-10
                and np.min(actual_constraints(z)) >= -3e-9
            ):
                solutions.append((val(z), z.copy(), float(max(0, -np.min(actual_constraints(z))))))

        for r in eligible.itertuples():
            accept(np.array([r.C1, r.C2, r.tier_cost / self.cmax]))
        if mode == "discrete":
            intervals = [(float(c), float(c)) for c in self.prices if c <= cap + 1e-12]
        else:
            intervals = [
                (float(a), float(min(b, cap)))
                for a, b in zip(self.prices[:-1], self.prices[1:], strict=True)
                if a <= cap + 1e-12
            ]
        if len(self.prices) == 1:
            intervals = [(self.cmin, self.cmin)]

        def refine(z, a, b):
            l0, h0 = self.ranges(a)
            l1, h1 = self.ranges(b)
            width = b - a
            ls = (l1 - l0) / width if width > 1e-13 else np.zeros(2)
            hs = (h1 - h0) / width if width > 1e-13 else np.zeros(2)
            li = l0 - ls * a
            hi = h0 - hs * a

            def cons(z):
                c = z[2] * self.cmax
                return np.r_[
                    z[:2] - floor,
                    z[:2] - (li + ls * c),
                    (hi + hs * c) - z[:2],
                    self.sl * c + self.ic - self.fx(z[:2]),
                    -(eq[:, :3] @ z + eq[:, 3]),
                ]

            def cjac(z):
                fx = max(self.fx(z[:2]), 1e-200)
                g = self.a * np.maximum(z[:2], 0) ** (self.b - 1) * fx ** (1 - self.b)
                return np.vstack(
                    [
                        np.c_[np.eye(2), np.zeros(2)],
                        np.c_[np.eye(2), -ls * self.cmax],
                        np.c_[-np.eye(2), hs * self.cmax],
                        np.c_[np.tile(-g, (len(self.sl), 1)), self.sl * self.cmax],
                        -eq[:, :3],
                    ]
                )

            res = minimize(
                lambda z: -val(z),
                z,
                jac=jac,
                bounds=[(floor[0], 1), (floor[1], 1), (a / self.cmax, b / self.cmax)],
                constraints={"type": "ineq", "fun": cons, "jac": cjac},
                method="SLSQP",
                options={"ftol": 2e-12, "maxiter": 350},
            )
            accept(res.x)
            diags.append(
                dict(success=bool(res.success), violation=float(max(0, -np.min(cons(res.x)))))
            )

        for a, b in intervals:
            starts = []
            for c in np.unique([a, (a + b) / 2, b]):
                l, h = self.ranges(c)
                l = np.maximum(l, floor)
                if np.any(l > h + 1e-10):
                    continue
                for x in [l, h, (l + h) / 2, np.array([h[0], l[1]]), np.array([l[0], h[1]])]:
                    starts.append(np.r_[x, c / self.cmax])
            starts.extend(
                z for _, z, _ in solutions if a / self.cmax - 1e-10 <= z[2] <= b / self.cmax + 1e-10
            )
            for z in starts:
                refine(np.asarray(z), a, b)
        if not solutions:
            raise RuntimeError("No feasible target found; no infeasibility certificate.")
        local = max(solutions, key=lambda q: q[0])[0]
        probe = -np.inf
        if independent:
            # A monotone utility attains its maximum C2 at fixed C1 and cost. This
            # independent search eliminates C2 via both the CES and all linear bounds.
            def unpack(c, t):
                l, h = self.ranges(c)
                l = np.maximum(l, floor)
                upper1 = min(
                    h[0],
                    max(0, (self.level(c) ** self.b - self.a[1] * l[1] ** self.b) / self.a[0])
                    ** (1 / self.b),
                )
                if l[0] > upper1 + 1e-10 or l[1] > h[1] + 1e-10:
                    return None
                x = l[0] + t * max(0, upper1 - l[0])
                upper2 = min(
                    h[1],
                    max(0, (self.level(c) ** self.b - self.a[0] * x**self.b) / self.a[1])
                    ** (1 / self.b),
                )
                lower2 = l[1]
                for e in eq:
                    rhs = -(e[0] * x + e[2] * c / self.cmax + e[3])
                    if e[1] > 1e-12:
                        upper2 = min(upper2, rhs / e[1])
                    elif e[1] < -1e-12:
                        lower2 = max(lower2, rhs / e[1])
                    elif rhs < -1e-9:
                        return None
                if upper2 < lower2 - 1e-9:
                    return None
                return np.array([x, max(lower2, upper2), c / self.cmax])

            for a, b in intervals:

                def loss(q, a=a, b=b):
                    z = unpack(a + q[0] * (b - a), q[1])
                    return 1000.0 if z is None else -val(z)

                de = differential_evolution(
                    loss,
                    [(0, 1), (0, 1)],
                    seed=42,
                    popsize=10,
                    maxiter=120,
                    tol=1e-9,
                    atol=1e-11,
                    polish=False,
                )
                z = unpack(a + de.x[0] * (b - a), de.x[1])
                if z is not None:
                    probe = max(probe, val(z))
                    accept(z)
                    refine(z, a, b)
        value, z, violation = max(solutions, key=lambda q: (q[0], -q[1][2]))
        cost = z[2] * self.cmax
        l, h = self.ranges(cost)
        if bestcat is not None:
            assert value >= bestcat.v - 1e-8
        # Independent barycentric membership check for the selected joint-support point.
        membership = None
        if joint_hull:
            from .frontier import observed_hull_membership

            best_uncertified = value
            for candidate_value, candidate_z, candidate_violation in sorted(
                solutions, key=lambda q: (q[0], -q[1][2]), reverse=True
            ):
                membership = observed_hull_membership(self.profiles, candidate_z)
                if membership["inside"]:
                    value, z, violation = candidate_value, candidate_z, candidate_violation
                    cost = z[2] * self.cmax
                    l, h = self.ranges(cost)
                    break
            else:
                raise RuntimeError(
                    "No candidate passes independent joint-hull membership verification."
                )
            assert best_uncertified - value < 2e-7, (best_uncertified, value)
        return dict(
            C1=z[0],
            C2=z[1],
            cost=cost,
            spending=cost * self.scale,
            utility=self.utility(z[:2], w),
            value=value,
            gap_pct=100 * (value - bestcat.v) / value
            if bestcat is not None and value > 0
            else np.nan,
            catalog_model=None if bestcat is None else bestcat.model_id,
            catalog_value=None if bestcat is None else float(bestcat.v),
            range_mode=mode,
            joint_hull=joint_hull,
            C1_lower=l[0],
            C1_upper=h[0],
            C2_lower=l[1],
            C2_upper=h[1],
            frontier_level=float(self.level(cost)),
            frontier_score=float(self.fx(z[:2])),
            max_constraint_violation=violation,
            independent_probe_value=None if not np.isfinite(probe) else probe,
            independent_improvement=value - local,
            solver_successes=sum(r["success"] for r in diags),
            hull_membership_verified=None if membership is None else bool(membership["inside"]),
        )
