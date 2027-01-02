"""Window and substep identity checks on small synthetic geometry."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from prediction_geometry import differences
from study_trace import Capture


class WindowTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        np.array([[0, 1, 2]], dtype="<u4").tofile(self.root/"tri")
        self.job = dict(fps=30, topologyHash="one", triangles=dict(path="tri", shape=[1,3], bytes=12),
                        physics=dict(substeps=4))

    def trace(self, stride=4):
        x = np.tile(np.array([[0.,0.,0.], [1.,0.,0.], [0.,1.,0.]]), (1+8//stride,1,1))
        body = [x.copy()]
        return Capture(self.root, self.job, {}, x, body, body, [], stride)

    def test_published_indices_are_step_numbers(self):
        a, b = self.trace(), self.trace()
        b.cloth[2,1,2] = .002
        r, = differences(a,b,[1],{"late":(3,8)})
        self.assertEqual((r["firstStep"],r["peakStep"],r["peakPoint"]), (8,8,1))
        self.assertAlmostEqual(r["maxLocalMm"], 2.)
        with self.assertRaises(ValueError):
            list(differences(a,b,[1],{"empty":(5,7)}))

    def test_substeps_without_frames(self):
        a, b = self.trace(1), self.trace(1)
        b.cloth[6,0,2] = -.001
        r, = differences(a,b,[0],{"short":(5,7)})
        self.assertIsNone(r["frameNormal95Deg"])
        self.assertIsNone(r["frameNormalMaxDeg"])
        self.assertEqual(r["firstStep"], 6)
        self.assertAlmostEqual(r["peakMm"], 1.)

    def test_changed_target_is_invalid(self):
        a, b = self.trace(), self.trace()
        b.target[0][2,0,1] += .1
        with self.assertRaises(ValueError):
            list(differences(a,b,[1],{"full":(0,8)}))


if __name__ == "__main__":
    unittest.main()
