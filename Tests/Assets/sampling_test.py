"""A nearly even surface can have no height corrections for several steps."""
import unittest

import numpy as np

from sampling import even_altitudes, relax


class TestEvenTriangles(unittest.TestCase):
    def setUp(self):
        self.p = np.array([[0., 0., 0.], [2., 0., 0.], [1., 3. ** .5, 0.]])
        self.faces = np.array([[0, 1, 2]])
        self.rim = np.zeros(3, dtype=bool)

    def test_relax_empty_height_forces(self):
        result = relax(self.p, self.faces, self.rim, 2., lambda x, y, z: z)
        np.testing.assert_allclose(result, self.p, atol=1.e-10)

    def test_even_altitudes_empty_height_forces(self):
        # The height is above the target and inside the active margin.
        result = even_altitudes(self.p, self.faces, self.rim, target=1.65)
        np.testing.assert_allclose(result, self.p, atol=1.e-10)


if __name__ == "__main__":
    unittest.main()
