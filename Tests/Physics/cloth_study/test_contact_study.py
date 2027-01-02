"""Small deterministic oracles for accepted geometry and contact forces."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
import unittest

import numpy as np
from numpy.testing import assert_allclose

sys.path.insert(0, str(Path(__file__).resolve().parent))
from force_audit import (ACTIVATION, RESISTANCE, barrier_force, blend, coefficients,
                         extra_torque, friction)
from replay_trace import options
from surface_motion import track


class ReplayOptions(unittest.TestCase):
    def test_job_strict_and_tolerance_only(self):
        base = ["build", "saved", "new"]
        normal = options(base)
        self.assertIsNone(normal.tol)
        self.assertFalse(normal.strict)
        specific = options(base + ["--tol", ".00025"])
        self.assertEqual(specific.tol, .00025)
        self.assertFalse(specific.strict)
        strict = options(base + ["--strict", "--kappa", "40000000"])
        self.assertTrue(strict.strict)
        self.assertIsNone(strict.tol)
        self.assertEqual(strict.kappa, 4.e7)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            options(base + ["--strict", "--tol", ".00025"])


class Transfer(unittest.TestCase):
    def setUp(self):
        self.xyz = np.array([[-3, -3, 0.], [3, -3, 0.], [3, 3, 0.], [-3, 3, 0.]])*.001
        self.faces = np.array([[0, 1, 2], [0, 2, 3]])
        self.point = np.array([[-.001, .0001, .00149]])
        self.obs = np.tile(self.xyz, (3, 1, 1))
        self.p = np.tile(self.point, (3, 1, 1))

    def test_cross_and_reverse(self):
        self.p[1:, 0, 0] += [.002, .001]
        for faces in (self.faces, self.faces[:, ::-1], self.faces[::-1]):
            t = track(self.p, self.obs, self.obs, faces, .001)
            self.assertNotEqual(t["face"][0, 0], t["face"][1, 0])
            assert_allclose(t["net"][-1, 0], [.001, 0.], atol=1.e-16)
            assert_allclose(t["path"][-1, 0], .003, atol=1.e-16)

    def test_vertex_transport(self):
        self.p[:, 0, 0] = .0001  # exact shared edge
        t = track(self.p, self.obs, self.obs, self.faces, .001)
        self.assertFalse(t["ambiguous"].any())
        assert_allclose(t["path"], 0., atol=1.e-15)

    def test_common_motion(self):
        before = self.obs.copy()
        delta = np.array([.0006, 0, .0008])
        t = track(self.p+delta, self.obs+delta, before, self.faces, .001)
        assert_allclose(t["path"], 0., atol=1.e-15)
        assert_allclose(t["proxyNormal"], .0008)
        assert_allclose(t["proxyTangent"], .0006)
        for i, angle in enumerate([0., .6, 1.2]):
            c, s = np.cos(angle), np.sin(angle)
            rot = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.]]) @ np.array(
                [[c, 0, -s], [0, 1., 0], [s, 0, c]])
            self.obs[i] = self.xyz @ rot + i*delta
            self.p[i] = self.point @ rot + i*delta
        t = track(self.p, self.obs, self.obs, self.faces, .001)
        assert_allclose(t["path"], 0., atol=1.e-15)

    def test_loss_and_reentry(self):
        self.obs[1, :, 2] -= .01
        self.p[2, :, 0] += .0003
        t = track(self.p, self.obs, self.obs, self.faces, .001)
        self.assertEqual(t["reason"].ravel().tolist(), ["start", "away", "restart"])
        self.assertTrue(np.isnan(t["path"][1, 0]))
        self.assertEqual(t["path"][2, 0], 0)
        self.assertEqual(t["segment"][2, 0], 2)

    def test_fold_ambiguity_and_degeneracy(self):
        both = np.concatenate([self.obs, self.obs+[0., 0., .00298]], axis=1)
        faces = np.concatenate([self.faces, self.faces[:, ::-1]+4])
        t = track(self.p, both, both, faces, .001)
        self.assertTrue(np.all(t["reason"] == "ambiguous"))
        self.assertTrue(np.isnan(t["path"]).all())
        self.obs[1, :, 0] *= -1
        t = track(self.p, self.obs, self.obs, self.faces, .001)
        self.assertTrue(np.all(t["reason"][1:] == "flip"))
        self.obs[1] = 0.
        t = track(self.p, self.obs, self.obs, self.faces, .001)
        self.assertEqual(t["reason"][1, 0], "degenerate")


class Response(unittest.TestCase):
    def test_feature_weights(self):
        cases = (
            ([[1, 1, 1], [0, 0, 0], [4, 0, 0], [0, 4, 0]], [1., -.5, -.25, -.25]),
            ([[-1, 0, 1], [3, 0, 1], [0, -3, 0], [0, 1, 0]], [.75, .25, -.25, -.75]),
            ([[1, 0, 1], [0, 0, 0], [4, 0, 0], [0, 0, 0]], [1., -.75, -.25, 0]),
            ([[1, 0, 1], [1, 0, 0], [0, 0, 0], [0, 0, 0]], [1., -1, 0, 0]))
        for prim, (v, expected) in enumerate(cases):
            p = np.array([v], dtype=float)
            w, ratio = coefficients(p, p, prim)
            assert_allclose(w[0], expected)
            assert_allclose(blend(w, p), [[0, 0, 1]])
            self.assertGreaterEqual(ratio[0], 1.)

    def test_force(self):
        xi = .001
        h = ACTIVATION*(ACTIVATION+2*xi)

        def energy(q):
            x = q*q-xi*xi
            return RESISTANCE*((x-h)*np.log(x/h))**2

        d = np.array([.00118, .00135, .00149])
        a = 1.e-10
        expected = (energy(d-a)-energy(d+a))/(2*a)
        assert_allclose(barrier_force(d, xi), expected, rtol=1.e-7)
        assert_allclose(barrier_force(np.array([.0015, .002]), xi), 0., atol=1.e-22)
        with self.assertRaises(ValueError):
            barrier_force(np.array([xi]), xi)

    def test_mollifier_edge_couple(self):
        q = np.array([[[0., 0., 0.], [1., 0., 0.], [0., 0., 1.], [1., .01, 1.]]])
        d, xi = np.array([.00149]), np.array([.001])
        w, ratio = coefficients(q, q, 1)
        self.assertLess(ratio[0], 1.)
        assert_allclose(w.sum(), 0.)
        torque = extra_torque(q, q, d, xi, ratio, np.ones(1))
        h = ACTIVATION*(ACTIVATION+2*xi)
        energy = RESISTANCE*((d*d-xi*xi-h)*np.log((d*d-xi*xi)/h))**2

        def m(a):
            r = ((.01*np.cos(a)-np.sin(a))**2)/(.001*1.0001)
            return r*(2-r)

        assert_allclose(torque[:, 2], (m(-1.e-8)-m(1.e-8))*energy/2.e-8, rtol=1.e-7)

    def test_friction(self):
        du = np.array([[0., 0., 1.], [.5, 0., 1.], [2., 0., 1.], [-2., 0., 1.]])
        n = np.tile([0., 0., 1.], (4, 1))
        f = friction(du, n, np.ones(4)*.35, 1.)
        assert_allclose(f[:, 0], [0., -.2625, -.35, .35])
        assert_allclose(f[:, 1:], 0.)


if __name__ == "__main__":
    unittest.main()
