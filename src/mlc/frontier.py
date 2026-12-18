"""Explorer subset of mlc.frontier."""

import numpy as np


def _ces_scores(X: np.ndarray, a: np.ndarray, b: float) -> np.ndarray:
    """Evaluate positive-curvature CES without an artificial origin plateau.

    Homogeneity lets us scale each row by its largest coordinate before
    taking powers. At least one scaled coordinate is one, so positive
    weights keep the powered sum away from underflow even for tiny inputs.
    A positive floor on that sum would destroy strict monotonicity and
    could incorrectly turn dominated models into envelope anchors.
    """
    if not np.isfinite(b) or b <= 0.0:
        raise ValueError("CES curvature must be finite and strictly positive.")
    Xp = np.maximum(np.asarray(X, dtype=float), 0.0)
    scale = np.max(Xp, axis=1)
    scaled = np.divide(Xp, scale[:, None], out=np.zeros_like(Xp), where=scale[:, None] > 0.0)
    powered_sum = np.sum(np.asarray(a, dtype=float) * scaled**b, axis=1)
    return scale * powered_sum ** (1.0 / b)
