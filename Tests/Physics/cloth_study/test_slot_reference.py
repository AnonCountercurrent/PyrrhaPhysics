"""Boundary checks for a paired reference for the pinned strip."""
import unittest

from slot_targets import check_controls, reference_slices


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tip = dict(id="tool", vertexCount=178, faceCount=352)
        self.body = dict(id="body", vertexCount=8, faceCount=12, strength=1000.)
        self.a = [self.tip, self.body]
        self.b = [self.body]
        self.controls = dict(steps=304, substeps=4, frictionVelocity=.005, requestedResistance=4.e7,
                             minimumIterations=0, velocityPrediction=False, linearTolerance=1.e-7,
                             velocityTolerance=.005, newtonLimit=100, animatedColliderStrainRate=100.)

    def test_body_location(self):
        self.assertEqual(reference_slices(self.a, self.b, "tool"), (slice(178, 186), slice(352, 364)))
        self.assertEqual(reference_slices(self.a[::-1], self.b, "tool"), (slice(0, 8), slice(0, 12)))

    def test_wrong_tip(self):
        for uid in ("body", "missing"):
            with self.assertRaises(ValueError):
                reference_slices(self.a, self.b, uid)

    def test_different_body(self):
        for other in ([], self.a, [self.tip], [dict(self.body, strength=12.)]):
            with self.assertRaises(ValueError):
                reference_slices(self.a, other, "tool")

    def test_matching_settings_ignore_result_statistics(self):
        check_controls(dict(self.controls, advanceS=1., inputHash="a", peakNewton=18),
                       dict(self.controls, advanceS=3., inputHash="b", peakNewton=42))

    def test_missing_or_mixed_controls(self):
        for key in self.controls:
            other = self.controls.copy()
            other.pop(key)
            with self.assertRaises(ValueError):
                check_controls(self.controls, other)
            other[key] = 8
            with self.assertRaises(ValueError):
                check_controls(self.controls, other)


if __name__ == "__main__":
    unittest.main()
