"""Small, read-only data adapters for the ML Compass Explorer. No fitting or app state."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from mlc.decisions import approved_scenarios
from mlc.targets import TierDomain

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts"
STRUCTURAL = ARTIFACTS / "runs/primary/structural"
DECISIONS = ARTIFACTS / "analyses/decision_tables_20260923/table_values.csv"
TARGETS = ARTIFACTS / "analyses/tier_bounded_targets_20260923/targets_all.csv"
HEALTH_INPUTS = tuple(
    STRUCTURAL / "healthbench" / name
    for name in (
        "frontier.json",
        "frontier_assignments.parquet",
        "context_slopes.csv",
        "utility_coefficients.csv",
        "variants/primary/weights.json",
        "scenarios.json",
        "reference_catalog.parquet",
        "rankings.csv",
    )
)

# Fictional support team. Within each price tier, 1 leads on accuracy,
# 2 on clarity and 3 on the mean. Each price covers the reference frontier.
EXAMPLE = b"""model_id,cost,capability_1,capability_2
A1,0.06,0.52,0.20
A2,0.06,0.20,0.52
A3,0.06,0.40,0.40
B1,0.24,0.84,0.22
B2,0.24,0.22,0.84
B3,0.24,0.65,0.65
"""
TEMPLATE = b"""model_id,cost,capability_1,capability_2,utility_context_a,utility_context_b
basic,0.10,0.42,0.53,0.6,0.54
specialist,0.35,0.88,0.44,0.9,0.49
balanced,0.42,0.76,0.79,0.78,0.85
"""
# Retain and renormalize the first two Figure 1 coefficients.
BETA = (0.40 / 0.75, 0.35 / 0.75)


@dataclass(frozen=True)
class Catalogue:
    source: str
    version: str
    models: pd.DataFrame
    capabilities: tuple[str, ...]
    contexts: tuple[str, ...] = ()
    domain: TierDomain | None = None

    def utilities(self, weights: tuple[float, ...], supplied: bool) -> np.ndarray:
        if self.domain is not None:
            w = np.array(weights)
            return np.array([self.domain.utility(x, w) for x in self.models[["C1", "C2"]].values])
        cols = self.contexts if supplied else self.capabilities
        return self.models[list(cols)].to_numpy() @ weights


def parse_csv(data: bytes) -> Catalogue:
    """Read IDs literally. Reject ragged rows, implicit missing values and silent rescaling."""
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        header = [s.strip() for s in next(reader, [])]
        if len(set(header)) != len(header):
            raise ValueError("Column names must be unique.")
        if not {"model_id", "cost", "capability_1", "capability_2"}.issubset(header):
            raise ValueError("Include model_id, cost, capability_1, and capability_2.")
        n = sum(name.startswith("capability_") for name in header)
        caps = tuple(f"capability_{i + 1}" for i in range(n))
        contexts = tuple(name for name in header if name.startswith("utility_") and name[8:])
        if extra := set(header) - {"model_id", "cost", *caps, *contexts}:
            raise ValueError(
                f"Unexpected columns {sorted(extra)}. Number capabilities consecutively "
                "and use utility_<name> for context estimates."
            )
        records = []
        seen = set()
        for row in reader:
            line = f"CSV line {reader.line_num}"
            if len(row) != len(header):
                raise ValueError(f"{line} has {len(row)} fields. Expected {len(header)}.")
            record = dict(zip(header, (s.strip() for s in row), strict=True))
            name = record["model_id"]
            if not name or name in seen:
                raise ValueError(f"{line} needs a nonempty, unique model_id. Found {name!r}.")
            seen.add(name)
            for col in ("cost", *caps, *contexts):
                try:
                    value = float(record[col])
                    if not np.isfinite(value):
                        raise ValueError
                except ValueError as error:
                    raise ValueError(f"{line} needs a finite number in {col}.") from error
                if col == "cost" and value < 0:
                    raise ValueError(f"{line} has a negative cost.")
                if col in caps and not 0 <= value <= 1:
                    raise ValueError(f"{line} needs {col} on the 0–1 scale.")
                record[col] = value
            records.append(record)
    except (UnicodeDecodeError, csv.Error) as error:
        raise ValueError(f"Use a comma-delimited UTF-8 CSV. {error}") from error
    if not records:
        raise ValueError("Include at least one model beneath the CSV header.")
    return Catalogue(
        "upload", hashlib.sha256(data).hexdigest(), pd.DataFrame(records), caps, contexts
    )


def synthetic() -> Catalogue:
    fixture = parse_csv(EXAMPLE)
    return Catalogue("synthetic", "A1–B3 v2", fixture.models, fixture.capabilities)


def health_version() -> str:
    digest = hashlib.sha256()
    for path in HEALTH_INPUTS:
        digest.update(path.read_bytes())
    return "primary · tier_bounded_targets_20260923 · " + digest.hexdigest()[:16]


def healthbench() -> Catalogue:
    domain = TierDomain("healthbench", STRUCTURAL)
    ref = pd.read_parquet(STRUCTURAL / "healthbench/reference_catalog.parquet")
    ref = ref.set_index("model_id").loc[domain.cat.model_id].reset_index()
    np.testing.assert_allclose(
        ref[["C1", "C2", "reference_cost"]],
        domain.cat[["C1", "C2", "tier_cost"]],
        rtol=0,
        atol=1e-12,
    )
    ranks = pd.read_csv(STRUCTURAL / "healthbench/rankings.csv")
    scores = ranks.loc[(ranks.scenario == "S0") & (ranks.weighting == "equal_context")]
    models = ref[["model_id", "C1", "C2", "reference_cost"]].rename(
        columns={"reference_cost": "cost"}
    )
    models["benchmark"] = models.model_id.map(scores.set_index("model_id").benchmark)
    return Catalogue(
        "healthbench", health_version(), models, ("C1", "C2"), tuple(domain.slopes.index), domain
    )


def paper_scenarios(domain: TierDomain):
    return {
        s.name: s
        for s in approved_scenarios(
            domain.setting, **{key: domain.sc[key] for key in ("low", "high", "budget")}
        )
    }


def held_out() -> pd.DataFrame:
    """The paper's pooled fold/candidate estimates, including exact path integrals."""
    rows = pd.read_csv(DECISIONS)
    return rows.loc[(rows.setting == "healthbench") & (rows.policy == "Single-Model")].copy()
