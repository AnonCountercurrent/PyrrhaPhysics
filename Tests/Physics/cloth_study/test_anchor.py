"""Reference energy, derivatives and transactional return mapping for a flat contact."""
import math
import unittest

import numpy as np
from numpy.testing import assert_allclose


def evaluate(trial, stiffness, limit):
    if not (math.isfinite(stiffness) and stiffness > 0 and math.isfinite(limit) and limit >= 0):
        raise ValueError("Invalid tangential stiffness or cap")
    x = np.asarray(trial, float)
    if x.shape != (2,) or not np.all(np.isfinite(x)):
        raise ValueError("Invalid two-dimensional displacement")
    if not limit:
        return 0., np.zeros(2), np.zeros((2, 2)), np.zeros(2)
    dist = np.linalg.norm(x)
    if dist <= limit/stiffness:
        return .5*stiffness*dist**2, stiffness*x, stiffness*np.eye(2), x.copy()
    axis = x/dist
    energy = limit*dist-.5*limit**2/stiffness
    h = (limit/dist)*(np.eye(2)-np.outer(axis, axis))
    return energy, limit*axis, h, (limit/stiffness)*axis


class AnchorOracle(unittest.TestCase):
    def test_loading(self):
        state = np.zeros(2)
        for change, expected in ((.2, .2), (.3, .35), (-.1, .25), (-.8, -.35), (.35, 0.)):
            evaluate(state+[.02, .6], 1000., .35)
            energy, grad, h, pending = evaluate(state+[change*.001, 0], 1000., .35)
            self.assertAlmostEqual(grad[0], expected)
            self.assertAlmostEqual(pending[0]*1000, expected)
            state = pending
        assert_allclose(evaluate([.003, 0], 1000., 0.)[3], [0., 0.])

    def test_differentials(self):
        def f(x):
            return evaluate(x, 1000., .35)

        for x in (np.zeros(2), np.array([.0001, .0002]), np.array([-.0006, .0001])):
            _, g, h, _ = f(x)
            for b in np.eye(2):
                e = b*1.e-9
                assert_allclose((f(x+e)[0]-f(x-e)[0])/2.e-9, g@b, atol=1.e-9)
                assert_allclose((f(x+e)[1]-f(x-e)[1])/2.e-9, h@b, atol=1.e-6)
            self.assertGreaterEqual(np.linalg.eigvalsh(h).min(), -1.e-11)
        pivot = np.array([.00035, 0.])
        for d in (-1.e-10, 1.e-10):
            self.assertAlmostEqual((f(pivot+[d, 0])[0]-f(pivot)[0])/d, .35, places=6)

    def test_discrete_dissipation(self):
        state = np.zeros(2)
        work, loss = 0., 0.
        for step in np.array([[.2, 0], [.4, .3], [-.6, .2], [.1, -.4], [-.1, -.1]])*.001:
            trial = state+step
            _, grad, _, state = evaluate(trial, 1000., .35)
            slip = trial-state
            assert_allclose(grad@slip, .35*np.linalg.norm(slip), atol=1.e-14)
            work += grad@step
            loss += grad@slip
        self.assertGreater(loss, 0.)
        self.assertGreaterEqual(work, loss+500.*(state@state))

    def test_solver_scaling(self):
        for sub in (4, 8, 16):
            dt2 = (1./(30*sub))**2
            for v in ([.0001, 0.], [.0005, .0003]):
                base = evaluate(v, 1000., .35)
                scaled = evaluate(v, 1000.*dt2, .35*dt2)
                for a, b in zip(base[:3], scaled[:3]):
                    assert_allclose(a, b/dt2)
                assert_allclose(base[3], scaled[3])


if __name__ == "__main__":
    unittest.main()
