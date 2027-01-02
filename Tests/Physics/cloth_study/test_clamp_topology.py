"""The physical separation step depends on the sampled motion."""
import unittest

from clamp_topology import release_step


def samples(*pairs):
    return [dict(step=k, collider=b, proxy_margin_m=m*1.e-3)
            for k, pair in enumerate(pairs, 1) for b, m in enumerate(pair)]


class ReleaseTest(unittest.TestCase):
    def test_wait_for_both_sides(self):
        first = (.487, .487)
        out = (.51, .52)
        self.assertEqual(release_step(samples(first, out, out), 2, 3), 2)
        self.assertEqual(release_step(samples(first, (.501, .499), out, out), 2, 4), 3)

    def test_no_recontact_or_missing_tail(self):
        out = (.6, .6)
        for pairs in [(out, (.49, .6), out), ((.4, .4), out), ((.4, .4), (.3, .2))]:
            with self.assertRaises(ValueError):
                release_step(samples(*pairs), 1, len(pairs))

    def test_bad_records(self):
        rows = samples((.6, .6), (.7, .7))
        for bad in [rows[:-1], rows[1:]+[rows[-1]], samples((float("inf"), .4), (.6, .6))]:
            with self.assertRaises(ValueError):
                release_step(bad, 1, 2)
