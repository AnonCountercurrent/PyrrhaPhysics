"""Frame comparisons must use the captured region and the real Grab window."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from anchor_compare import compare, contacts, samples


class Shot:
    dt = 1/30
    stride = 4
    steps = np.arange(3)*stride
    target = []
    observed = [object()]
    job = dict(inputHash="same", startFrame=10, endFrame=12, clothId="band",
               physics=dict(colliders=[dict(id="plate")]))

    def __init__(self):
        self.cloth = np.zeros((3, 5, 3))

    def drives(self):
        yield (dict(kind="grab"), np.array([3, 4]), np.array([.2, 1.]),
               np.array([0., 1., 0.]), np.zeros((3, 2, 3)))


class ComparisonTest(unittest.TestCase):
    def test_frame_and_member(self):
        a, b = Shot(), Shot()
        a.cloth[1, 3, 1] = .003
        a.cloth[2, 4, 1] = .012
        profile = dict(center=3, windows={"released": [12,12]})
        rows = {(r["window"],r["region"]): r for r in compare(a,b,profile,[("sleeve",3,5)])}
        self.assertEqual(rows["all","all"]["testBrushMm"], 3.)
        self.assertEqual(rows["all","center"]["peakMm"], 3.)
        self.assertEqual(rows["all","sleeve"]["localVertex"], 1)
        self.assertEqual(rows["all","sleeve"]["peakFrame"], 12)
        self.assertEqual(rows["released","local"]["peakMm"], 12.)
        self.assertNotIn("testBrushMm", rows["released","all"])

    def test_limits(self):
        for p in [dict(center=2), dict(vertices=[5]), dict(windows=dict(bad=[9,11])),
                  dict(vertices=[3,3])]:
            with self.assertRaises(ValueError):
                samples(Shot(), p)

    def test_repeated_pair_is_invalid(self):
        with TemporaryDirectory() as d:
            f = Path(d)/"anchor-pairs.csv"
            f.write_text("step,body,point\n1,0,3\n1,0,3\n")
            with self.assertRaises(ValueError):
                list(contacts(f.parent,Shot(),{},[],False,2))
            f.write_text("step,body,point\n1,0,3\n2,0,3\n")
            r, = contacts(f.parent, Shot(), dict(center=3), [], False, 2)
            self.assertEqual((r["centerPairs"],r["vertices"]), (2,1))
