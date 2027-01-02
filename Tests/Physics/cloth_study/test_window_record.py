"""Accepted-state timing, partial files and frozen support are independent."""
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from grip_window import features_by_position
from window_record import FEATURE, POINT, confirmed_kappa, contacts, coverage, samples


def row(k, update=None, count=0):
    if update is None:
        update = k+1
    return (struct.pack("<if", k, 1.) + bytes(POINT.itemsize)
            + struct.pack("<ii", update, count))


class WindowTests(unittest.TestCase):
    def test_clock(self):
        data = row(116)+row(117, -1, -1)
        poses, events, known = samples(data, 1, 116, 117, 117)
        self.assertEqual(known, {116})
        self.assertFalse(events)
        rows = list(coverage(({"vertices": [203]}, poses, known, [], {})))
        self.assertEqual([(r["update"], r["support"]) for r in rows], [(117, False), (None, None)])

    def test_incomplete_and_shifted(self):
        valid = row(0)+row(1)
        for data in (b"", valid[:-1], valid+b"x", row(1)+row(0), row(0, 0)+row(1),
                     row(0, 2)+row(1), row(0)+row(1, -1, -1), row(0)+row(1, count=1)):
            with self.assertRaises(ValueError):
                samples(data, 1, 0, 1, 2)
        with self.assertRaises(ValueError):
            samples(row(2), 1, 2, 2, 2)

    def test_owner_weight_and_limit(self):
        cloth = np.array([[0., 0., 0.], [.01, 0., 0.]])
        body = np.array([[0., 0., .0012]])
        features = np.zeros(1, FEATURE)
        features["primitive"] = 2
        features["ids"] = [2, 0, 1, -1]
        features["p"][0, :3] = np.vstack([body, cloth])

        def evaluate(mu):
            f = contacts([(5, features)], [0, 1], cloth, body, .001,
                         dict(radius=.0005, friction=mu), 1.e8, None)
            return features_by_position(f, 0, {0, 1}, 4, 4)

        self.assertEqual(evaluate(.3), {(4, 0): {"PE": 1, "limitPE": 1}})
        self.assertEqual(evaluate(0.), {(4, 0): {"PE": 1}})
        for bad in ([0, 2, 1, -1], [3, 0, 1, -1], [2, 1, 1, -1]):
            features["ids"] = bad
            with self.assertRaises(ValueError):
                evaluate(.3)

    def test_no_effective_value_without_evidence(self):
        with TemporaryDirectory() as tmp:
            log = Path(tmp)/"log.txt"
            for text in ("", "CUDA started", "Contact default kappa 100000000"):
                log.write_text(text, encoding="utf8")
                with self.assertRaises(ValueError):
                    confirmed_kappa(log)
            log.write_text("Contact default kappa 100000000 is clamped to [321.5]", encoding="utf8")
            self.assertEqual(confirmed_kappa(log), 321.5)
