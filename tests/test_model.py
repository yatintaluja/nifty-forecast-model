"""Tests for the numeric core in model.py.

The reference functions below are the ones daily.py used to define inline, copied
verbatim from the commit before they moved into model.py. The first test asserts the
moved versions give the same numbers, so the refactor is checkable rather than assumed.
"""

import unittest

import numpy as np
import pandas as pd

import model


# --- reference: the inline implementations from the original daily.py -----------------

def ref_fit(Z, y, l2=50.):
    A = np.c_[np.ones(len(Z)), Z]
    b = np.zeros(A.shape[1])
    P = np.eye(A.shape[1]) * l2
    P[0, 0] = 0
    for _ in range(50):
        p = 1 / (1 + np.exp(-A @ b))
        b -= np.linalg.solve((A * (p * (1 - p))[:, None]).T @ A + P, A.T @ (p - y) + P @ b)
    return b


def ref_pr(b, Z):
    return 1 / (1 + np.exp(-(np.c_[np.ones(len(Z)), Z] @ b)))


def ref_auc(y, p):
    rk = pd.Series(p).rank().values
    n1 = y.sum()
    return (rk[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1))


def ref_levels(last, vix, quantiles):
    # The original line was: lv=[round(last*np.exp(z*vx/np.sqrt(252))) for z in zq]
    # with vx = float(df.vix.iloc[-1]) / 100, so the VIX is divided by 100 first.
    vx = vix / 100
    return [round(last * np.exp(z * vx / np.sqrt(252))) for z in quantiles]


class ModelMatchesTheOriginal(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(20261207)
        n, k = 400, 12
        Z = rng.normal(size=(n, k))
        logit = Z[:, 0] * 0.8 - Z[:, 3] * 0.4 + rng.normal(scale=0.5, size=n)
        self.Z = Z
        self.y = (logit > 0).astype(float)

    def test_fit_and_predict_are_unchanged(self):
        b_new = model.fit(self.Z, self.y)
        b_old = ref_fit(self.Z, self.y)
        np.testing.assert_allclose(b_new, b_old, rtol=0, atol=1e-12)
        np.testing.assert_allclose(model.predict(b_new, self.Z), ref_pr(b_old, self.Z), atol=1e-12)

    def test_auc_is_unchanged(self):
        p = ref_pr(ref_fit(self.Z, self.y), self.Z)
        self.assertAlmostEqual(model.auc(self.y, p), ref_auc(self.y, p), places=12)

    def test_close_levels_are_unchanged(self):
        quantiles = np.array([-1.8, -0.6, 0.0, 0.6, 1.9])
        self.assertEqual(model.close_levels(25931.5, 14.97, quantiles), ref_levels(25931.5, 14.97, quantiles))


class Properties(unittest.TestCase):
    def test_predictions_are_probabilities(self):
        rng = np.random.default_rng(7)
        Z = rng.normal(size=(200, 4))
        y = (Z[:, 1] > 0).astype(float)
        p = model.predict(model.fit(Z, y), Z)
        self.assertTrue(np.all(p >= 0) and np.all(p <= 1))

    def test_the_model_learns_a_real_signal(self):
        rng = np.random.default_rng(11)
        Z = rng.normal(size=(800, 3))
        y = (Z[:, 0] + rng.normal(scale=0.6, size=800) > 0).astype(float)
        p = model.predict(model.fit(Z, y), Z)
        self.assertGreater(model.auc(y, p), 0.8)

    def test_auc_endpoints(self):
        y = np.array([0.0, 0.0, 1.0, 1.0])
        self.assertEqual(model.auc(y, np.array([0.1, 0.2, 0.8, 0.9])), 1.0)
        self.assertEqual(model.auc(y, np.array([0.9, 0.8, 0.2, 0.1])), 0.0)

    def test_brier(self):
        self.assertEqual(model.brier([1.0, 0.0], [1, 0]), 0.0)
        self.assertAlmostEqual(model.brier([0.5, 0.5], [1, 0]), 0.25)

    def test_levels_rise_with_the_quantile_and_widen_with_volatility(self):
        quantiles = np.array([-1.0, 0.0, 1.0])
        levels = model.close_levels(25000, 15.0, quantiles)
        self.assertLess(levels[0], levels[1])
        self.assertLess(levels[1], levels[2])
        calm = model.close_levels(25000, 8.0, quantiles)
        wild = model.close_levels(25000, 30.0, quantiles)
        self.assertLess(wild[0], calm[0])
        self.assertGreater(wild[2], calm[2])


if __name__ == "__main__":
    unittest.main()
