"""Independent tests of the moving point to triangle chart and transfer policy."""
import unittest

import numpy as np
from numpy.testing import assert_allclose

from test_anchor import evaluate


def frame(triangle):
    u, v = triangle[1:]-triangle[0]
    length = np.linalg.norm(u)
    if length <= 1.e-9:
        raise ValueError("Short edge")
    u /= length
    skew = v@u
    v -= skew*u
    height = np.linalg.norm(v)
    if min(height, length) <= max(1.e-9, 1.e-7*max(height, length)):
        raise ValueError("Uncertain chart")
    v /= height
    return np.stack((u, v, np.cross(u, v))), (length, height, skew)


def point(q, weights):
    bases, (length, height, skew) = frame(q[1:])
    u, v, n = bases
    r = q[0]-weights@q[1:]
    z = n@r
    jac = np.array([bases[:2], *(-weights[:, None, None]*bases[:2])])
    jac[2, 0] += ((v@r)*v+z*n)/length
    jac[2, 1] -= ((u@r)*v+skew*z*n/height)/length
    jac[3, 1] += z*n/height
    jac[1] = -jac[0]-jac[2]-jac[3]
    return bases[:2]@r, jac


def source(key, prior, triangle, side, normal, count=1):
    if count != 1 or key not in prior:
        return 0
    old, winding, previous = prior[key]
    if winding != side or normal@previous <= .99999:
        return 0
    return {3: 1, 2: 2}.get(len(set(old).intersection(triangle)), 0)


class Transport(unittest.TestCase):
    q = np.array([[.01, .002, .0015], [-.04, -.03, .0], [.09, -.01, .0], [.03, .08, .0]])
    weights = np.array([.45, .3, .25])

    def test_common_motion(self):
        d0 = point(self.q, self.weights)[0]
        old = frame(self.q[1:])[0]
        for rotation in (np.eye(3), np.array([[0., 1, 0], [-1, 0, 0], [0, 0, 1]]),
                         np.array([[0., 1, 0], [0, 0, 1], [1, 0, 0]])):
            y = self.q@rotation+[.435, 1.1, -.292]
            diff = point(y, self.weights)[0]-d0
            assert_allclose(diff, 0., atol=1.e-15)
            for frozen in (np.zeros(2), [.00003, -.00001]):
                world = frame(y[1:])[0][:2].T@(frozen+diff)
                assert_allclose(world, frozen@old[:2]@rotation, atol=1.e-15)

    def test_shape_and_gradient(self):
        y = self.q*np.array([.9, 1.37, 1.2])
        y[3, 2] += .02
        value, j = point(y, self.weights)
        for initial in (np.array([.00002, -.00001]), np.array([.00003, .00015])):
            _, gradient, h, _ = evaluate(initial, 1200., .06)
            grad = np.einsum("vij,i->vj", j, gradient)
            a = j.transpose(1, 0, 2).reshape(2, -1)
            self.assertGreater(np.linalg.eigvalsh(a.T@h@a).min(), -1.e-10)
            assert_allclose(grad.sum(axis=0), 0., atol=1.e-14)
            assert_allclose(np.cross(y, grad).sum(axis=0), 0., atol=1.e-14)

            def energy(z):
                shift = point(z, self.weights)[0]-value
                return evaluate(initial+shift, 1200., .06)[0]

            for i in range(12):
                change = np.zeros_like(y)
                change.ravel()[i] = 1.e-8
                fd = (energy(y+change)-energy(y-change))/2.e-8
                self.assertAlmostEqual(fd, grad.ravel()[i], delta=1.e-9)

    def test_ambiguous_frames(self):
        for end in ((.5, 0., 0.), (.5, 1.e-9, 0.), (.5, 1.e-10, 0.)):
            with self.assertRaises(ValueError):
                frame(np.array([[0., 0., 0.], [1., 0., 0.], end]))

    def test_distinct_contacts(self):
        n = np.array([0., 0., 1.])
        key = ("shirt", 8, "hand")
        prior = {key: ((0, 1, 2), 1, n)}
        self.assertEqual(source(key, prior, (2, 0, 1), 1, n), 1)
        self.assertEqual(source(key, prior, (2, 1, 3), 1, n), 2)
        for other in [("liner", 8, "hand"), ("shirt", 8, "arm"), ("shirt", 9, "hand")]:
            self.assertFalse(source(other, prior, (0, 1, 2), 1, n))
        for face, side, orient, count in [((0, 1, 2), -1, n, 1), ((0, 2, 1), -1, -n, 1),
                                          ((2, 3, 4), 1, n, 1), ((2, 1, 3), 1, -n, 1),
                                          ((0, 1, 2), 1, n, 2), ((0, 1, 2), 1, n, 0)]:
            self.assertFalse(source(key, prior, face, side, orient, count))
        self.assertFalse(source(key, {}, (0, 1, 2), 1, n))


if __name__ == "__main__":
    unittest.main()
