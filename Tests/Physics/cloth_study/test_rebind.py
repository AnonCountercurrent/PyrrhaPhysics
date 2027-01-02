import unittest

import numpy as np

from rebind_study import transport


class TestRebinding(unittest.TestCase):
    def setUp(self):
        self.x = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]])*.01
        self.turn = np.array([[0.,1.,0.],[-1.,0.,0.],[0.,0.,1.]])
        self.path = np.stack([self.x, self.x@self.turn+.30, self.x+1.])

    def test_update_follows_rotation(self):
        updated = self.x+[.02,0.,0.]
        q, err = transport(self.path,0,updated)
        np.testing.assert_array_equal(q[0],updated.astype("<f4"))
        np.testing.assert_allclose(q[1],updated@self.turn+.30,atol=2.e-8)
        self.assertLess(err,1.e-14)

    def test_reject_an_ambiguous_planar_fit(self):
        with self.assertRaises(ValueError):
            transport(self.path[:,:3],0,self.x[:3])

    def test_reject_distortion_and_reflection(self):
        reflected = self.path.copy()
        reflected[1,:,0] *= -1
        self.path[1,0,0] += .0005
        for case in (self.path, reflected):
            with self.assertRaises(ValueError):
                transport(case,0,self.x)


if __name__ == "__main__":
    unittest.main()
