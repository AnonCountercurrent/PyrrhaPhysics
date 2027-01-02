"""Analytic strip and projection checks without Maya or CUDA."""
import unittest
import numpy as np

from band_reach import norm, project_pair, reach, rectangle, stretches


class StripTests(unittest.TestCase):
    def setUp(self):
        self.x = np.array([[x, y, z] for x, z in ((-3., 0.), (0., 4.), (3., 0.))
                           for y in (-1., 1.)])
        self.tri = np.array([[0, 2, 3], [0, 3, 1], [4, 5, 3], [4, 3, 2]])
        self.uv = rectangle(self.x, self.tri, 2)

    def test_unroll_both_diagonals_and_reverse(self):
        np.testing.assert_array_equal(self.uv[:, 0], [0, 0, 5, 5, 10, 10])
        other = rectangle(self.x[:, [2, 0, 1]]+17, self.tri[::-1, ::-1], 2)
        np.testing.assert_allclose(self.uv, other)
        np.testing.assert_allclose(stretches(self.uv, self.tri, self.x), 1.)

    def test_reject_bad_grid(self):
        for bad in (self.tri[:-1], self.tri[[0, 0, 2, 3]], self.tri[[0, 1, 2, 2]],
                    np.array([[0, 5, 2]]), np.array([[0, 4, 4]])):
            with self.assertRaises(ValueError):
                rectangle(self.x, bad, 2)
        shifted = self.x.copy()
        shifted[3, 0] += .01
        with self.assertRaises(ValueError):
            rectangle(shifted, self.tri, 2)

    def test_principal_stretch_includes_shear(self):
        maps = np.array([[[1., .3, 0.], [0., .9, .1]], [[1.2, 0., 0.], [0., 1., 0.]]])
        x = self.uv@maps
        peak = np.linalg.svd(maps, compute_uv=False)[:, 0]
        np.testing.assert_allclose(stretches(self.uv, self.tri, x), np.tile(peak[:, None], (1, 4)))

    def test_one_or_both_balls(self):
        a, b = np.array([-3., 0., 0.]), np.array([3., 0., 0.])
        q = np.array([[0., 0., 0.], [0., 0., 8.], [4., 0., 0.], [-5., 0., 0.]])
        np.testing.assert_allclose(project_pair(q, a, b, 5., 5.),
                                   [[0., 0., 0.], [0., 0., 4.], [2., 0., 0.], [-2., 0., 0.]])
        np.testing.assert_allclose(project_pair(a, a, b, 10., 2.), [1., 0., 0.])
        np.testing.assert_allclose(project_pair(q, a, b, 3., 3.), np.zeros_like(q))
        with self.assertRaises(ValueError):
            project_pair(q, a, b, 2., 3.)

    def test_entire_pinned_edge_can_rule_out_center_line_solution(self):
        ids = np.array([2])
        target = np.array([[[0., -4., 0.]]])
        r = reach(self.x, self.uv, 2, ids, target)
        # Two same-row anchors have a total chord below the 10 mm rest length.
        self.assertLess(norm(target-self.x[[0, 4]]).sum(), 10.)
        self.assertTrue(r.exact.all())
        self.assertEqual(r.pin.item(), 1)
        self.assertAlmostEqual(r.ratio.item(), np.sqrt(34./29.))
        self.assertAlmostEqual(r.distance.item(), 5.-np.sqrt(20.))
        self.assertAlmostEqual(reach(self.x, self.uv, 2, ids, target, 1.1).distance.item(), 0.)

    def test_stretched_solution_can_beat_unit_bound(self):
        ids = np.array([2, 3])
        actual = self.x.copy()
        actual[ids, 2] += 1.
        q = actual[ids]
        r = reach(self.x, self.uv, 2, ids, q)
        self.assertTrue((r.distance > 0).all())
        upper = stretches(self.uv, self.tri, actual).max()
        self.assertTrue((r.ratio <= upper+1.e-12).all())
        np.testing.assert_allclose(reach(self.x, self.uv, 2, ids, q, upper).distance, 0., atol=1.e-8)

    def test_invalid_brush_and_cap(self):
        for ids in ([0], [2, 2], [-1], [4], [3.5]):
            with self.assertRaises(ValueError):
                reach(self.x, self.uv, 2, np.array(ids), np.zeros((len(ids), 3)))
        with self.assertRaises(ValueError):
            reach(self.x, self.uv, 2, np.array([3]), np.zeros((1, 3)), .9)


    def test_material_path_unfolds_and_retraces(self):
        from band_reach import path_samples
        for a, b in [(0, 5), (1, 5), (2, 1), (4, 0)]:
            knots = path_samples(self.uv, self.tri, a, b)
            self.assertAlmostEqual(norm(np.diff(knots@self.x, axis=0)).sum(), norm(self.uv[a]-self.uv[b]))
            reverse = path_samples(self.uv, self.tri, b, a)
            np.testing.assert_allclose(knots@self.x, (reverse@self.x)[::-1], atol=1.e-8)
        with self.assertRaises(ValueError):
            path_samples(self.uv, self.tri, 1, 1)


if __name__ == "__main__":
    unittest.main()
