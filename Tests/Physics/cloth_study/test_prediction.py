import unittest

from prediction_audit import audit, classify, legacy, summarize


class PredictionTests(unittest.TestCase):
    def test_boundaries_and_zero(self):
        self.assertEqual(classify(.25, 1., .1), (True, True))
        self.assertEqual(classify(.25001, 1., .1), (True, False))
        for d in (0., -1., float("nan"), float("inf")):
            for values in ((d, 1., .1), (.25, d, .1), (.25, 1., d)):
                self.assertEqual(classify(*values), (False, False))

    def test_no_history_across_restart_skips_or_frames(self):
        def candidate(step, j, drop, gain, ok):
            return dict(step=step, j=j, previousGain=drop, accepted=int(ok), gain=gain)
        samples = [candidate(1, 2, 1., .01, True), candidate(1, 3, .1, 0., False),
                   candidate(1, 4, .01, .001, True), candidate(1, 6, .001, .0001, True),
                   candidate(2, 7, .0001, .00001, True)]
        checked = legacy(samples)
        self.assertEqual([r["marked"] for r in checked], [0, 1, 0, 0, 0])
        self.assertIsNone(summarize(checked)["remainingCoverage"])

    def test_missing_denominators(self):
        result, flags = audit([])
        self.assertEqual(flags, [])
        self.assertEqual(result["attempts"], 0)
        for name in ("precision", "coverage", "gainShare", "peakRollbackError"):
            self.assertIsNone(result[name])

    def test_restart_is_not_a_rejection(self):
        def row(i, kind, start, end, reason, flag=False):
            return dict(step=1, iteration=i, kind=kind, start=start, raw=end, kept=end,
                        marked=int(flag), comparable=int(flag), ratio=1, alpha=1,
                        attempt=int(reason != "skip"), reason=reason,
                        priorNewtonDrop=16, priorExtraDrop=1, newtonDrop=2)
        data = [row(3,"newton",30,14,"kept"), row(3,"extra",14,13,"accepted"),
                row(4,"newton",13,11,"kept",True), row(4,"extra",0,0,"skip",True)]
        result, flags = audit(data)
        self.assertEqual((result["attempts"],result["extraSkip"],result["rejected"]), (1,1,0))
        self.assertEqual(len(flags), 1)
        data[-1]["marked"] = 0
        with self.assertRaises(ValueError):
            audit(data)


if __name__ == "__main__":
    unittest.main()
