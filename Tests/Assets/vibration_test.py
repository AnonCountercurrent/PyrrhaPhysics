"""Analytic checks for the arm-lift measurements, independent of any simulation."""
import unittest

import numpy as np

from drape_relative import Reference
from drape_vibration import highpass, normals_at, reversals, summary


class LiftMeasurements(unittest.TestCase):
    def test_constant_velocity_and_cubic_drift(self):
        t = np.arange(12, dtype=float)
        smooth = np.column_stack((t + 2, t**2, t**3 - t))
        alternating = (-1.)**t[:, None] * np.array([3., 4., 0.])
        track = np.stack((smooth, smooth + alternating), axis=1)
        values, metric = summary(20, track, [8, 42])
        np.testing.assert_array_equal(values[:, 0], 0.)
        np.testing.assert_array_equal(values[:, 1], 5.)
        self.assertEqual((metric["frame"], metric["vertex"]), (20, 42))
        with self.assertRaises(ValueError):
            highpass(track[:4])

    def test_moving_triangle_removes_rigid_motion(self):
        # The cloth travels with its support except for one known normal offset.
        body = np.array([[3., 2., 5.], [3., 6., 5.], [3., 2., 9.]])
        face = np.array([[0, 1, 2]])
        garment = np.array([[5., 3., 6.], [5., 4., 6.]])
        ref = Reference(body, face, garment, np.array([0, 0]))
        traces = []
        for i in range(10):
            c, s = np.cos(.7*i), np.sin(.7*i)
            rotation = np.array([[c, s, 0.], [-s, c, 0.], [0., 0., 1.]])
            shift = np.array([4.*i, -3.*i, 12.])
            pose = garment.copy()
            pose[1, 0] += (-1.)**i * 1.5
            traces.append(ref.displacement(body @ rotation + shift, pose @ rotation + shift))
        values, metric = summary(12, np.array(traces), [80, 25])
        np.testing.assert_allclose(values[:, 0], 0., atol=1.e-12)
        np.testing.assert_allclose(values[:, 1], 1.5, atol=1.e-12)
        self.assertEqual(metric["vertex"], 25)

    def test_repeated_turns_and_threshold(self):
        # Absolute frame numbers 18..25 produce four windows centred at 20..23.
        x = np.array([[0., 3., 0., 3., 0., 3., 0., 3.],
                      [0., 2., 0., 2., 0., 2., 0., 2.],
                      [0., 0., 0., 0., 9., 0., 0., 0.],
                      [0., 0., 0., 3., 0., 3., 0., 0.]]).T
        track = np.zeros(x.shape + (3,))
        track[:, :, 0] = x
        counts, stats = reversals(20, track, np.array([77, 7, 5, 1]))
        np.testing.assert_array_equal(counts, [1, 1, 2, 1])
        self.assertEqual((stats["vertices"], stats["peakFrame"]), (2, 22))
        self.assertEqual((stats["maxReversals"], stats["lastTurn"], stats["vertex"]), (6, 24, 77))
        one, quiet = reversals(20, track[:5, 1:3], np.array([7, 5]))
        np.testing.assert_array_equal(one, [0])
        self.assertIsNone(quiet["peakFrame"])

    def test_right_angle_corners_are_not_reversals(self):
        square = np.array([[0., 0., 0.], [3., 0., 0.], [3., 3., 0.], [0., 3., 0.], [0., 0., 0.]])
        counts, stats = reversals(5, square[:, None], np.array([14]))
        np.testing.assert_array_equal(counts, [0])
        self.assertEqual(stats["maxReversals"], 0)
        self.assertIsNone(stats["vertex"])

    def test_vertex_normal_is_weighted_by_area(self):
        xyz = np.array([[0., 0., 0.], [1., 0., 0.], [0., 4., 0.], [0., 0., 3.]])
        triangles = np.array([[0, 1, 2], [1, 0, 3]])
        normal = normals_at(triangles, np.array([0, 2, 3]), xyz)
        np.testing.assert_allclose(normal, [[0., .6, .8], [0., 0., 1.], [0., 1., 0.]])


if __name__ == "__main__":
    unittest.main()
