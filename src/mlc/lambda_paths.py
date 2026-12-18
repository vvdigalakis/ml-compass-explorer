"""Explorer subset of mlc.lambda_paths."""

import numpy as np


def upper_envelope(utility: np.ndarray, cost: np.ndarray, upper: float) -> list[tuple]:
    """Exact intervals (left, right, model index) for max(u-lambda*c).

    Input order resolves otherwise identical lines. The finite catalog envelope
    is built in slope order; neither grid spacing nor held-out tuning is used.
    """
    utility, cost = np.asarray(utility, float), np.asarray(cost, float)
    if utility.shape != cost.shape or upper <= 0 or not np.isfinite(cost).all():
        raise ValueError("An envelope needs equal-length utility/cost and finite positive domain.")
    eligible = np.flatnonzero(np.isfinite(utility))
    ordered = sorted(eligible, key=lambda i: (-cost[i], -utility[i], i))
    lines, starts = [], []
    for index in ordered:
        if lines and cost[index] == cost[lines[-1]]:
            continue  # The highest intercept, then first input model, already won.
        start = -np.inf
        while lines:
            previous = lines[-1]
            start = (utility[previous] - utility[index]) / (cost[previous] - cost[index])
            if start > starts[-1]:
                break
            lines.pop()
            starts.pop()
        if not lines:
            start = -np.inf
        lines.append(int(index))
        starts.append(float(start))
    intervals = []
    for position, index in enumerate(lines):
        left = max(0.0, starts[position])
        right = min(upper, starts[position + 1] if position + 1 < len(lines) else upper)
        if right > left:
            intervals.append((left, right, index))
    return intervals
