from types import SimpleNamespace
import unittest

import numpy as np

from grip_release import divide, pull, support_intervals
from grip_window import features_by_position


class SupportWindow(unittest.TestCase):
    def test_loss_and_reacquisition(self):
        flags = [1, 0, 1, 1, 1, 0, 0, 1, 0, 1, 1]
        self.assertEqual(support_intervals(flags, 3), [(3, 4), (7, 7), (9, 10)])
        self.assertEqual(support_intervals([0, 0, 0], 2), [])
        with self.assertRaises(ValueError):
            support_intervals(flags, 11)

    def test_member_force_times(self):
        batch = dict(body=np.array([0, 1, 0, 0]), step=np.array([2, 2, 2, 3]),
                     ids=np.array([[5, 6, 12, 13], [3, 16, -1, -1],
                                   [2, 11, 12, 13], [10, 5, 6, 7]]),
                     reaction=np.array([[0., 3., 4.], [1., 2., 0.], [4., 0., 0.], [0., 0., 1.]]),
                     shear=np.array([[1., 0., 0.], [0., 0., 3.], [0., 2., 0.], [-1., 0., 0.]]))
        n, p, t = divide([batch], 10, 5, 5, 0, 4)
        np.testing.assert_array_equal(n[0, 1], [0., 3., 4.])
        np.testing.assert_array_equal(p, [[0., 5., 1., 0.], [0., 4., 0., 0.]])
        np.testing.assert_array_equal(t[0, :, 0], [0., 0., 1., -1.])
        np.testing.assert_array_equal(t[1, :, 1], [0., 0., 2., 0.])
        batch["ids"][0, 0] = 1
        with self.assertRaisesRegex(ValueError, "crosses"):
            divide([batch], 10, 5, 5, 0, 4)

    def test_painted_force(self):
        p = dict(initialState="rest", material=dict(arealDensity=.25),
                 driveFrequencyRadPerSec=10., fixedWorldVertices=[])
        z = SimpleNamespace(job=dict(physics=p), areas=lambda: np.array([.01, .02, .03]),
                            cloth=np.zeros((2, 3, 3)))
        targets = np.zeros((2, 2, 3))
        targets[:, :, 2] = [.001, .002]
        drive = (dict(kind="grab", grabStiffness=2.), np.array([0, 2]),
                 np.array([.5, 1.]), np.array([0., 1.]), targets)
        force, _ = pull(z, drive)
        np.testing.assert_allclose(force, [[0., 0., 0.], [0., 0., .00325]])
        p["fixedWorldVertices"] = [2]
        with self.assertRaisesRegex(ValueError, "Pinned"):
            pull(z, drive)

    def test_step_and_colliders(self):
        data = dict(step=np.array([4,5,6,6,6,7,7,8]), body=np.array([0,0,0,0,1,0,0,0]),
                    load=np.array([1,1,1,1,1,0,1,1]),ratio=np.array([1,1,1,1,1,1,0,1]),
                    limit=np.array([1,1,0,1,1,0,0,1]),
                    primitive=np.array([0,0,1,2,2,0,0,0]),ids=np.tile([9,42,90,91],(8,1)),
                    weights=np.tile([0.,.25,-.25,0.],(8,1)))
        counts = features_by_position([data],0,{9,42},4,6)
        self.assertEqual(counts,{(4,42):{"PT":1,"limitPT":1},
                                 (5,42):{"EE":1,"PE":1,"limitPE":1}})
