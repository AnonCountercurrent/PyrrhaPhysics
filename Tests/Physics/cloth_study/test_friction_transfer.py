"""Small oracle panels for load and whole-fabric holdouts."""
import unittest

import numpy as np

from friction_supplement import calibrated
from friction_transfer import compare, holdout, metrics, predict_one


class TransferChecks(unittest.TestCase):
    def setUp(self):
        idx = np.arange(6*5*3*3).reshape(6, 5, 3, 3)
        self.panel = .05+(idx % 29)/20

    def test_constant_proxy_returns_training_mean(self):
        y = np.array([.23, .36, .43, .88])
        prediction = predict_one(np.ones((4, 2)), y, np.array([2., 5.]))
        self.assertAlmostEqual(prediction, y.mean())

    def test_ridge_scale_and_intercept(self):
        # Standardized inputs are [-1, 1], unit penalty, query at +1.
        pred = predict_one(np.array([[2.], [6.]]), np.array([.5, 1.5]), np.array([6.]))
        self.assertAlmostEqual(pred, 1+1/3.)

    def test_entire_holdout_is_unseen_except_proxies(self):
        original = self.panel.copy()
        other = original.copy()
        other[2, 2:] += 100.
        _, a, _ = compare(original)
        _, b, _ = compare(other)
        # Subtract the known change of ground truth. Only the direct reference
        # may have used the other observations from the query fabric.
        np.testing.assert_allclose(b[2, :, :-1]+100., a[2, :, :-1], atol=1.e-12)
        np.testing.assert_allclose(b[2, :, -1], a[2, :, -1], atol=1.e-12)

    def test_omitted_trial_cannot_enter_features(self):
        changed = self.panel.copy()
        changed[:, :, :, 1] += 4.
        keys, a, hits = compare(self.panel, held=1)
        _, b, _ = compare(changed, held=1)
        self.assertEqual(len(keys), 9)
        self.assertEqual(a.shape, (6, 9, 6))
        self.assertEqual(hits.shape, a.shape)
        np.testing.assert_allclose(b+4., a, atol=1.e-12)
        self.assertIsNone(list(metrics(a, hits))[-1]["withinThree"])

    def test_low_load_targets_are_held_out(self):
        lo = self.panel[:, :, 1, 0].copy()
        _, a, hits = compare(self.panel, low=lo)
        self.assertIsNone(hits)
        lo[4] += 2.
        _, b, _ = compare(self.panel, low=lo)
        self.assertEqual(a.shape, (6, 3, 6))
        np.testing.assert_allclose(b[4]+2., a[4], atol=1.e-12)

    def test_rejects_self_prediction_and_missing_data(self):
        with self.assertRaises(ValueError):
            holdout(self.panel[:, :, 0, 0], 2, (2, 3))
        with self.assertRaises(ValueError):
            compare(self.panel, proxies=(3, 3))
        with self.assertRaises(ValueError):
            compare(self.panel, low=np.ones((4, 2)))
        self.panel[0, 1, 1, 2] = np.nan
        with self.assertRaises(ValueError):
            compare(self.panel)

    def test_rounding_bound_uses_both_printed_columns(self):
        signal = np.array([.622, .622, .622])
        values, _, ok = calibrated(signal, np.array([.5, .5008, .502]), 100.)
        np.testing.assert_allclose(values, [.5]*3)
        np.testing.assert_array_equal(ok, [True, True, False])
