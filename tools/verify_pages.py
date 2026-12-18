"""Compare the real Pages engine with Python and saved paper tables, without deployment."""

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = os.getenv("MLC_REFERENCE_SRC")
sys.path.insert(0, REFERENCE or str(ROOT / "src"))

from mlc.explorer import Scenario, evaluate, score_table
from mlc.explorer_sources import (
    EXAMPLE,
    STRUCTURAL,
    TARGETS,
    TEMPLATE,
    healthbench,
    paper_scenarios,
    parse_csv,
    synthetic,
)


def cases():
    demo = synthetic()
    rng = np.random.default_rng(8549)
    for lam in (0, 1.1, 0.25 / 0.18, 2, 3):
        for budget in (0, 0.06, 0.24, 1):
            yield demo, Scenario(lam, budget, weights=(0.5, 0.5), pin="A3"), None
    for _ in range(80):
        w = rng.uniform(0.01, 0.99)
        yield (
            demo,
            Scenario(
                lam=rng.uniform(0, 5),
                budget=rng.random(),
                weights=(w, 1 - w),
                floors=tuple(rng.uniform(0, 0.6, 2)),
                a=rng.uniform(0.01, 0.99),
                b=rng.uniform(1.1, 8),
                c0=rng.uniform(0.1, 3),
                d=rng.uniform(0.1, 0.9),
            ),
            None,
        )
    health = healthbench()
    domain = health.domain
    for name, p in paper_scenarios(domain).items():
        for hull in (False, True):
            yield (
                health,
                Scenario(
                    p.cost_sensitivity,
                    p.budget_cap or domain.cmax,
                    tuple(p.compliance_floors.get(k, 0) for k in health.capabilities),
                    tuple(domain.weight("ALL_equal_context")),
                    rule="benchmark_rank",
                    hull=hull,
                ),
                name,
            )
    for i, context in enumerate(["ALL_empirical_frequency", *health.contexts]):
        s = Scenario(
            lam=(0.1, 0.7, 1.3, 2.2)[i % 4],
            budget=(domain.cmax, 0.046, 0.089)[i % 3],
            floors=(0.05, 0.07),
            weights=tuple(domain.weight(context)),
            rule="benchmark_per_cost",
            hull=bool(REFERENCE) and i % 5 == 0,
        )
        yield health, s, None
    for i in range(6):
        yield (
            health,
            Scenario(
                lam=rng.uniform(0.01, 3),
                budget=rng.uniform(0.052, 0.12),
                floors=tuple(rng.uniform(0.05, 0.4, 2)),
                weights=tuple(rng.dirichlet(np.ones(len(health.contexts)))),
                hull=bool(REFERENCE) and i % 2 == 0,
            ),
            None,
        )
    for floors, budget in [((0, 0), 0), ((1, 1), domain.cmax), ((0.8, 0.8), 0.08)]:
        yield (
            health,
            Scenario(1, budget, floors, tuple(domain.weight("ALL_equal_context"))),
            None,
        )
    yield parse_csv(EXAMPLE), Scenario(weights=(0.5, 0.5), pin="A1"), None
    yield (
        parse_csv(TEMPLATE),
        Scenario(lam=0, weights=(0, 1), supplied=True, pin="basic"),
        None,
    )
    yield (
        parse_csv(
            b"model_id,cost,capability_1,capability_2,capability_3\nA,0,0,0,1\nB,0,1,0,0"
        ),
        Scenario(floors=(0, 0, 0), weights=(0.1, 0.2, 0.7)),
        None,
    )


def request(data, s, name):
    mode = {"healthbench": "health", "synthetic": "demo", "upload": "csv"}[data.source]
    config = dict(
        asdict(s), mode=mode, compare="pin:" + s.pin if s.pin else s.rule or ""
    )
    models = None
    if mode == "csv":
        models = [
            {
                "id": r.model_id,
                "cost": r.cost,
                "x": [r[k] for k in data.capabilities],
                "u": [r[k] for k in data.contexts],
            }
            for _, r in data.models.iterrows()
        ]
    return {"s": config, "models": models, "preset": name}


def verify():
    if REFERENCE:
        import mlc.explorer

        if (
            Path(mlc.explorer.__file__).resolve().parent
            != Path(REFERENCE).resolve() / "mlc"
        ):
            raise RuntimeError(
                "MLC_REFERENCE_SRC must point to the reference src directory"
            )
        print("Python comparison includes independent joint hull solves.")
    else:
        from build_pages import build

        if build() != (ROOT / "docs/data.js").read_text(encoding="utf-8"):
            raise AssertionError("Stale website data")
        print("Comparing joint hull presets to archived targets.")
    jobs = list(cases())
    payload = [request(*case) for case in jobs]
    engine = "\n".join(
        (ROOT / "docs" / file).read_text() for file in ("data.js", "engine.js")
    )
    js = (
        engine
        + """
    const jobs=JSON.parse(require("fs").readFileSync(0,"utf8"));
    const out=jobs.map(({s,models,preset})=>{
        if(preset)s={...Compass.initial('health',preset),hull:s.hull};
        return Compass.evaluate(models||compassData[s.mode==='health'?'models':'demo'],s)
    });
    console.log(JSON.stringify(out));
    """
    )
    got = json.loads(
        subprocess.check_output(
            ["node", "-e", js], input=json.dumps(payload), text=True
        )
    )
    saved = pd.read_csv(TARGETS, float_precision="round_trip").query(
        'setting=="healthbench" and context=="ALL_equal_context"'
    )
    ranks = pd.read_csv(
        STRUCTURAL / "healthbench/rankings.csv", float_precision="round_trip"
    )
    stats = {}

    def compare(group, a, b, tol):
        delta = float(np.max(np.abs(np.asarray(a) - np.asarray(b))))
        stats[group] = max(stats.get(group, 0.0), delta)
        if not delta <= tol:
            raise AssertionError((group, delta, a, b))

    for i, ((data, s, name), r) in enumerate(zip(jobs, got, strict=True)):
        try:
            # The standalone Python subset lacks observed_hull_membership.
            # Use its common catalogue, then compare hull targets to saved rows.
            if s.hull and not REFERENCE:
                from dataclasses import replace

                result = evaluate(data, replace(s, hull=False), s.lam)
            else:
                result = evaluate(data, s, s.lam)
            assert r["status"] == result.status, (result.status, r["status"])
            assert len(r["eligible"]) == result.eligible
            assert set(result.outside) == set(r["outside"])
            assert sorted(r["ties"]) == sorted(result.ties)
            py = score_table(data, s)
            compare(
                "all model values",
                [m["value"] for m in r["rows"]],
                py.value.to_numpy(),
                1e-12,
            )
            for key in ("best", "baseline"):
                v = getattr(result, key)
                assert (r[key]["id"] if r[key] else None) == (v.model_id if v else None)
            for key in (
                ("rule",) if s.hull and not REFERENCE else ("rule", "total", "catalog")
            ):
                expected = getattr(result, key + "_gap")
                if expected is None:
                    assert r[key] is None
                else:
                    compare(key + " regret", r[key], expected, 1e-7)
            if result.ideal:
                v = result.ideal
                t = r["ideal"]
                compare("feasibility", r["violation"], 0, 1e-8)
                coord = [*t["x"], t["cost"]]
                if not s.hull or REFERENCE:
                    # A zero C2 slope in every active context makes utility
                    # independent of C2. Feasibility, cost, C1, utility, net
                    # value and regret must still agree for these profiles.
                    reference = [*v.capabilities, v.cost]
                    flat_c2 = data.source == "healthbench" and not any(
                        w and b
                        for w, b in zip(s.weights, data.domain.beta[:, 1], strict=True)
                    )
                    if flat_c2:
                        delta = abs(coord[1] - reference[1])
                        stats["flat C2 representative difference"] = max(
                            delta, stats.get("flat C2 representative difference", 0)
                        )
                        compare(
                            "Python C1 and cost (flat C2)",
                            coord[::2],
                            reference[::2],
                            1e-6,
                        )
                    else:
                        compare("Python coordinates and cost", coord, reference, 1e-6)
                    compare("Python ideal value", t["value"], v.value, 1e-7)
                    compare("Python ideal utility", t["utility"], v.utility, 1e-7)
            if name:
                row = saved[
                    (saved.scenario == name) & (saved.joint_hull == s.hull)
                ].iloc[0]
                compare(
                    "paper coordinates and cost",
                    coord,
                    [row.C1, row.C2, row.cost],
                    1e-7,
                )
                compare("paper ideal value", t["value"], row.value, 1e-7)
                compare("paper ideal utility", t["utility"], row.utility, 1e-7)
                ranking = ranks[
                    (ranks.scenario == name) & (ranks.weighting == "equal_context")
                ].set_index("model_id")
                assert set(ranking.index) == {m["id"] for m in r["eligible"]}
                assert (
                    row.catalog_model
                    == r["best"]["id"]
                    == ranking.deployment_rank.idxmin()
                )
                compare(
                    "paper model values",
                    [m["value"] for m in r["eligible"]],
                    [ranking.loc[m["id"]].net_value for m in r["eligible"]],
                    1e-12,
                )
        except Exception:
            print("Failed case", i, name, s, r["ideal"], flush=True)
            raise
    print(f"Passed {len(got)} scenarios. Maximum absolute errors")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    verify()
