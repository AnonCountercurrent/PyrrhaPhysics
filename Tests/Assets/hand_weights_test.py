"""Digit weights must follow the visible pads and nails during a pinch."""
import unittest

import numpy as np
from scipy.sparse.csgraph import connected_components

from anatomy import skin_weights
from hands import forearm
from surface_net import adjacency


class HandSkin(unittest.TestCase):
    def check_pads(self, side):
        arm, nails = forearm(side)
        prefix = "L_" if side > 0 else "R_"
        digits = ["Index", "Middle", "Ring", "Little", "Thumb"]
        names, w = skin_weights(arm)
        p, faces = arm.geometry
        np.testing.assert_allclose(w.sum(axis=1), 1., atol=1.e-7)
        self.assertGreaterEqual(w.min(), 0.)
        # All five distal surfaces are distinct below the webs.
        mask = p[:, 1] < 791.
        graph = adjacency(faces, np.zeros(len(p), bool))
        n, labels = connected_components(graph[mask][:, mask], directed=False)
        self.assertEqual(n, 5)
        assigned = []
        for component in range(n):
            rows = w[mask][labels == component]
            active = [name for name, total in zip(names, rows.sum(axis=0)) if total > 0.]
            bones = {name[:-1] for name in active}
            self.assertEqual(len(bones), 1, active)
            assigned.extend(bones)
        self.assertCountEqual(assigned, [prefix + d for d in digits])
        names, weights = skin_weights(nails)
        for digit, segment in zip(digits, np.split(weights, 5)):
            np.testing.assert_allclose(segment[:, names.index(prefix + digit + "3")], 1.)

    def test_left(self):
        self.check_pads(1)

    def test_right(self):
        self.check_pads(-1)


if __name__ == "__main__":
    unittest.main()
