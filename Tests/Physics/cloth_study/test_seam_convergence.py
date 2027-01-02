"""Synthetic checks on read-only axis displacement logs."""
import unittest

from seam_convergence import verify_residual


class Translation(unittest.TestCase):
    def setUp(self):
        self.row = dict(dx=0., dy=-.000003, dz=.000002, axis=1, point=42, residualM=.000003,
                        hostMaxM=.000003, limitM=.000001, velocityMS=.0003, exceedingPoints=2, converged=0)

    def test_signed_axis_and_threshold(self):
        r = verify_residual(self.row,.01,90)
        self.assertAlmostEqual(r["mmS"],.3)
        self.assertAlmostEqual(r["ratioToLimit"],3.)
        self.assertEqual((r["axis"],r["point"],r["passed"]),("y",42,0))
        edge = dict(self.row,limitM=.000003,exceedingPoints=0,converged=1)
        self.assertEqual(verify_residual(edge,.01,90)["passed"],1)

    def test_reject_disagreement(self):
        for k,v in dict(dx=float("nan"),hostMaxM=.000004,point=90,axis=2,
                        velocityMS=.003,limitM=0,converged=1,exceedingPoints=0).items():
            with self.subTest(field=k), self.assertRaises(ValueError):
                verify_residual(dict(self.row,**{k:v}),.01,90)
