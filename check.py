"""Verify saved inputs and reproduce the two examples without a web server."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from mlc.explorer import (  # noqa: E402
    Scenario,
    evaluate,
    frontier_contour,
    frontier_profile,
    score_table,
)
from mlc.explorer_sources import (  # noqa: E402
    STRUCTURAL,
    TARGETS,
    healthbench,
    held_out,
    paper_scenarios,
    synthetic,
)


def check():
    inputs = json.loads((ROOT / "inputs.json").read_text())
    for path, digest in inputs.items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Input checksum mismatch for {path}")

    example = synthetic()
    for penalty, name in ((1.1, "B3"), (2, "A3")):
        result = evaluate(example, Scenario(weights=(0.5, 0.5), lam=penalty), penalty)
        np.testing.assert_equal(result.best.model_id, name)

    data = healthbench()
    domain = data.domain
    np.testing.assert_equal(len(data.models), 33)
    np.testing.assert_equal(held_out().empty, False)
    targets = pd.read_csv(TARGETS, float_precision="round_trip")
    target = targets.loc[~targets.joint_hull].set_index("scenario")
    ranking = pd.read_csv(STRUCTURAL / "healthbench/rankings.csv", float_precision="round_trip")
    configs = paper_scenarios(domain)
    for name, config in configs.items():
        s = Scenario(
            lam=config.cost_sensitivity,
            budget=config.budget_cap or domain.cmax,
            floors=tuple(config.compliance_floors.get(k, 0.0) for k in data.capabilities),
            weights=tuple(domain.weight("ALL_equal_context")),
        )
        eligible = score_table(data, s).query("eligible").set_index("model_id")
        expected = ranking.loc[
            (ranking.scenario == name) & (ranking.weighting == "equal_context")
        ].set_index("model_id")
        np.testing.assert_equal(sorted(eligible.index), sorted(expected.index))
        np.testing.assert_allclose(
            eligible.loc[expected.index].value, expected.net_value, rtol=0, atol=1e-12
        )
        result = evaluate(data, s, s.lam)
        ref = target.loc[name]
        np.testing.assert_equal(result.best.model_id, ref.catalog_model)
        ideal = result.ideal
        np.testing.assert_allclose(
            [*ideal.capabilities, ideal.cost, ideal.utility, ideal.value],
            [ref.C1, ref.C2, ref.cost, ref.utility, ref.value],
            rtol=0,
            atol=1e-7,
        )
    _, levels, _, _ = frontier_profile(data, Scenario())
    for level in levels:
        xy = frontier_contour(data, Scenario(), level)
        np.testing.assert_allclose(domain.fx(xy), level, atol=1e-12, rtol=0)
    print(
        f"Passed {len(inputs)} checksums, B3 and A3, {len(configs)} HealthBench scenarios, and {len(levels)} frontier curves."
    )


if __name__ == "__main__":
    check()
