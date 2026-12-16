"""The maths behind the daily model, kept apart from the network so it can be tested.

`daily.py` fetches prices and builds the feature frame; everything numeric lives here.
The functions are the ones `daily.py` used to define inline, moved out unchanged.
"""

import numpy as np
import pandas as pd


def fit(Z, y, l2=50.0):
    """Ridge-penalised logistic regression fitted by Newton steps. Returns coefficients."""
    A = np.c_[np.ones(len(Z)), Z]
    b = np.zeros(A.shape[1])
    P = np.eye(A.shape[1]) * l2
    P[0, 0] = 0
    for _ in range(50):
        p = 1 / (1 + np.exp(-A @ b))
        b -= np.linalg.solve((A * (p * (1 - p))[:, None]).T @ A + P, A.T @ (p - y) + P @ b)
    return b


def predict(b, Z):
    """Probability of the positive class for each row of Z."""
    return 1 / (1 + np.exp(-(np.c_[np.ones(len(Z)), Z] @ b)))


def auc(y, p):
    """Rank-based area under the ROC curve."""
    rk = pd.Series(p).rank().values
    n1 = y.sum()
    return (rk[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1))


def brier(p, y):
    """Mean squared error of probabilistic forecasts."""
    return float(np.mean((np.asarray(p, dtype=float) - np.asarray(y, dtype=float)) ** 2))


def close_levels(last, vix, quantiles):
    """Close levels implied by the historical standardised next-day moves.

    last: the latest close, vix: India VIX in percent, quantiles: historical quantiles
    of (next-day log return / daily sigma). The sigma comes from the VIX, as it does in
    `daily.py`, so a level moves with the volatility the market is pricing.
    """
    sigma = vix / 100 / np.sqrt(252)
    return [round(last * np.exp(z * sigma)) for z in quantiles]
