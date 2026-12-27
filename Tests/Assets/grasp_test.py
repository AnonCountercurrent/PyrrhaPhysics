"""Small CPU-only fixtures for the hem measurement and matched control checks."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from drape_grasp import boundary, summarize
from drape_metrics import sha


def job(root, active):
    root.mkdir()
    def save(name, value, dtype="float32"):
        a = np.array(value, dtype=dtype)
        a.tofile(root / name)
        return dict(path=name, bytes=a.nbytes, shape=a.shape, type=dtype)
    p = np.array([[0, 1, 0], [1, 1, 0], [0, 2, 0], [1, 2, 0]], dtype=float)
    shirt = np.repeat(p[None, :, :], 3, axis=0)
    goal = np.repeat(p[None, :2, :], 5, axis=0)
    goal[1:4, :, 1] += .1
    settings = dict(initialization="sag-free-v2", gravityY=-9.81, selfContact=True,
                    fixedWorldVertices=[], drives=[dict(kind="grab")], substeps=2)
    spec = dict(jobId=root.name, inputHash=root.name, clothId="A", topologyHash="B", startFrame=0,
                endFrame=2, fps=30, physics=settings, vertexCount=4)
    spec["driveStreams"] = dict(
        strengths=save("strengths", [0, .5, 1., .5, 0] if active else [0]*5),
        weights=save("weights", [1, 1]),
        indices=save("ids", [0, 1], "uint32"),
        targets=save("targets", goal))
    spec.update(samples=save("samples", shirt), triangles=save("triangles", [[0, 1, 2], [1, 3, 2]], "uint32"),
                motion=save("motion", np.ones((5, 3, 3))),
                colliderTriangles=save("body", [[0, 1, 2]], "uint32"))
    (root / "job.json").write_text(json.dumps(spec))
    if active:
        shirt[1, :2, 1] += .075
        shirt[2, :2, 1] += .005
    spec["positions"] = save("positions", shirt)
    spec["outputHash"] = sha(root / "positions")
    (root / "result.json").write_text(json.dumps(spec))
    return root


class Grasp(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.lift = job(self.base / "lift", True)
        self.free = job(self.base / "free", False)

    def test_goals_are_not_displacement(self):
        data, rows = summarize(self.lift, self.free)
        self.assertEqual(data["edge"], [0, 1])
        self.assertEqual(data["firstActive"], .5)
        self.assertEqual(data["release"], 2.)
        self.assertEqual(data["peakFrame"], 1)
        self.assertAlmostEqual(data["peakLiftMm"], 75., places=3)
        self.assertAlmostEqual(data["finalLiftMm"], 5., places=3)
        self.assertAlmostEqual(rows[1]["goalLiftMm"], 100., places=3)
        self.assertAlmostEqual(rows[1]["errorMm"], 25., places=3)
        self.assertEqual(data["controlPeakMm"], 0.)

    def test_motion_must_match(self):
        np.zeros((5, 3, 3), "<f4").tofile(self.free / "motion")
        with self.assertRaisesRegex(ValueError, "motion"):
            summarize(self.lift, self.free)

    def test_control_is_passive(self):
        with self.assertRaisesRegex(ValueError, "active grab"):
            summarize(self.lift, self.lift)

    def test_triangle_diagonal(self):
        edges = boundary(np.array([[0, 1, 2], [1, 3, 2]]))
        self.assertEqual(len(edges), 4)
        self.assertNotIn((1, 2), map(tuple, edges))
        with self.assertRaisesRegex(ValueError, "Non-manifold"):
            boundary(np.array([[0, 1, 2], [1, 0, 3], [0, 1, 4]]))


if __name__ == "__main__":
    unittest.main()
