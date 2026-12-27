"""Check the two supported linear knit maps on a newly generated texture set."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from character import textile


class KnitDye(unittest.TestCase):
    def test_maya_encoding(self):
        with tempfile.TemporaryDirectory() as temp:
            raw = Path(temp)/"linear"
            maya = Path(temp)/"试衣 Maya"
            textile(raw)
            textile(maya, maya=True)
            common = {"Arm_dye.png", "Complexion_dye.png", "Complexion_roughness.png",
                      "Iris_dye.png", "Jersey_normal.png", "Jersey_roughness.png"}
            self.assertEqual({p.name for p in raw.iterdir()}, common | {"Jersey_dye.png"})
            self.assertEqual({p.name for p in maya.iterdir()}, common | {"Jersey_dye_x32.png"})
            for filename in common:
                self.assertEqual((raw/filename).read_bytes(), (maya/filename).read_bytes())
            with Image.open(raw/"Jersey_dye.png") as linear, Image.open(maya/"Jersey_dye_x32.png") as encoded:
                self.assertEqual(encoded.mode, "L")
                self.assertEqual(linear.size, encoded.size)
                original = np.asarray(linear, dtype=float)/65535.
                recovered = np.asarray(encoded, dtype=float)/(255.*32.)
                self.assertGreater(original.max(), .01)
                self.assertLessEqual(np.abs(recovered-original).max(), .5/(255.*32.))


if __name__ == "__main__":
    unittest.main()
