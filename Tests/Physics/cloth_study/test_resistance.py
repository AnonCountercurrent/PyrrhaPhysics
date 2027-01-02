from pathlib import Path
import tempfile
import unittest

from force_audit import resistance_from_log


class ResistanceTests(unittest.TestCase):
    def test_incomplete_or_transcoded(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"worker.txt"
            for buf in [b"", "Contact default kappa 1e8 is clamped to [3e7]".encode("utf-16")]:
                path.write_bytes(buf)
                with self.assertRaises(ValueError):
                    resistance_from_log(path)

    def test_scene_limit(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"worker.txt"
            path.write_text("No adjustment recorded")
            self.assertEqual(resistance_from_log(path, 2.5e7), 2.5e7)
            default = "[warning] Contact default kappa 100000000 is clamped to [174188902.74309283]\n"
            explicit = "Contact kappa 100000000 for model (1,3) is clamped to 174188902.74309283"
            path.write_text(default + explicit)
            self.assertEqual(resistance_from_log(path), 174188902.74309283)
            with self.assertRaises(ValueError):
                resistance_from_log(path, 2.5e7)
            path.write_text(default + explicit.replace("174188902.74309283", "10000001"))
            with self.assertRaises(ValueError):
                resistance_from_log(path)
            path.write_text("Contact kappa is clamped to an unknown bound")
            with self.assertRaises(ValueError):
                resistance_from_log(path)


if __name__ == "__main__":
    unittest.main()
