import unittest

from release_strength import equal_area, estimated_keys, weights_at_rest


class StrengthTests(unittest.TestCase):
    def test_area_partition(self):
        pts = [(0., 0., 0.), (1., 0., 0.), (1., 3., 0.), (0., 3., 0.)]
        self.assertEqual(weights_at_rest(pts, [0, 1, 2, 0, 2, 3]), [1., .5, 1., .5])

    def test_target_recedes(self):
        d = [2., 4., 6., 8., 10.]
        keys = estimated_keys(d)
        for i in range(5):
            self.assertAlmostEqual(d[i]*keys[i], 2.-i/2.)

    def test_no_increase(self):
        self.assertEqual(estimated_keys([1., 2., .25, 2., 3.]), [1., .375, .375, .125, 0.])

    def test_power_and_trapezoidal_integral(self):
        for p in (.3, 1., 3., 11.):
            expected = [(1-i/8)**p for i in range(9)]
            result, actual = equal_area(expected)
            self.assertAlmostEqual(actual, p)
            self.assertAlmostEqual(sum(result), sum(expected))

    def test_norms_and_work_do_not_cancel_the_same_way(self):
        import numpy as np
        from unload_metrics import loads
        x = np.zeros((3, 2, 3), float)
        x[1:, :, 0] = [[.5, -.5], [.75, -.75]]
        target = np.zeros_like(x)
        target[:, :, 0] = [1., -1.]
        totals, net, work = loads(target, x, np.array([2., 2.]), np.array([1., .5, 0.]))
        np.testing.assert_allclose(totals, [4., 1., 0.])
        np.testing.assert_allclose(net, 0.)
        np.testing.assert_allclose(work, [0., .5, 0.])

    def test_recoil_work(self):
        import numpy as np
        from unload_metrics import loads
        x = np.array([[[0., 0., 0.]], [[-.5, 0., 0.]]])
        target = np.array([[[1., 0., 0.]], [[1., 0., 0.]]])
        _, _, work = loads(target, x, np.array([2.]), np.array([1., 1.]))
        self.assertAlmostEqual(work[1], -1.5)

    def test_entrance_is_not_the_whole_sheet(self):
        import numpy as np
        from unload_metrics import outer_motion
        x = np.zeros((305, 1271, 3))
        x[207, 0, 0] = .1  # before the entrance window
        x[208, 620, 1] = .001
        x[209, 1240, 2] = .002
        x[210, 1249, 0] = .004
        q, rim, edge, sheet = outer_motion(x, np.zeros_like(x), 4)
        self.assertEqual((q["edgeMm"], q["edgeAt"], q["edgePoint"]), (2., 52.25, 1240))
        self.assertEqual((q["sheetMm"], q["sheetAt"], q["sheetPoint"]), (4., 52.5, 1249))
        self.assertEqual(q["sheetFrameMm"], 1.)
        self.assertEqual(q["edgeFrameMm"], 1.)
        self.assertEqual((rim[208], edge[209], sheet[210]), (1., 2., 4.))

    def test_signed_far_lift_uses_second_highest(self):
        import numpy as np
        from unload_metrics import outer_motion
        x = np.zeros((609, 1271, 3))
        x[80, [0, 31, 620, 1240], 1] = [.002, .001, .01, -.1]
        x[82, [0, 1240], 1] = [.003, .005]
        q = outer_motion(x, np.zeros_like(x), 8)[0]
        self.assertEqual(q["farLiftFrameMm"], 1.)
        self.assertEqual(q["farLiftStepMm"], 3.)
        self.assertEqual(q["farLiftAt"], 10.25)

    def test_reject_outer_mismatch(self):
        import numpy as np
        from unload_metrics import outer_motion
        x = np.zeros((305, 1271, 3))
        y = x.copy()
        y[0, 0, 0] = .001
        for base in [y, x[:-1], x[:, :-1]]:
            with self.assertRaises(ValueError):
                outer_motion(x, base, 4)

    def test_bad_keys(self):
        for seq in ([0, 1, 1], [1., float("nan"), 1.], [1, 1, -1], [1]):
            with self.assertRaises(ValueError):
                estimated_keys(seq)
        for keys in ([1., 1., 0.], [1., .2, .3, 0.], [1., 0.], [1., 0., 0.]):
            with self.assertRaises(ValueError):
                equal_area(keys)


if __name__ == "__main__":
    unittest.main()
