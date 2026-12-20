"""Reference plane intersections and adversarial cases for the local clearance study."""
import unittest

import numpy as np

from fold_lines import EDGE_EPS, PARALLEL, Grid, Hit, independent, measure, raster


def reference(point, vertices, faces):
    """Use the plane equation then 3D oriented area ratios, independent of the raster grid."""
    triangles = vertices[faces]
    a,b,c = triangles.transpose(1,0,2)
    normal = np.cross(b-a,c-a)
    norm = np.linalg.norm(normal,axis=1)
    ok = np.flatnonzero(abs(normal[:,2])>PARALLEL*norm)
    n = normal[ok]
    origins = np.tile([*point,0.],(len(n),1))
    origins[:,2] = np.sum(n*(a[ok]-origins),axis=1)/n[:,2]
    relative = triangles[ok]-origins[:,None,:]
    cross = np.cross(relative[:,[1,2,0]],relative[:,[2,0,1]])
    bary = np.einsum("ijk,ik->ij",cross,n)/norm[ok,None]**2
    good = np.flatnonzero(bary.min(axis=1)>=-EDGE_EPS)
    return sorted(Hit(float(origins[i,2]),int(ok[i]),int(np.sign(n[i,2])),tuple(bary[i])) for i in good)


def verify(point, meshes, groups):
    for mesh,hits in zip(meshes,groups):
        if hits is None:
            continue
        truth = reference(point,*mesh)
        for group, other in ((hits,truth),(truth,hits)):
            for p in group:
                assert any(p.sign==t.sign and abs(p.z-t.z)<1.e-6 for t in other), (point,p,other)
        for h in hits:
            q = np.array(h.bary) @ mesh[0][mesh[1][h.face]]
            assert np.max(abs(q-[*point,h.z]))<1.e-7


def patch(z):
    return [[-1.,-1.,z],[1.,-1.,z],[1.,1.,z],[-1.,1.,z]]


class Cuts(unittest.TestCase):
    def setUp(self):
        self.grid = Grid([-.2,0.,.2],[0.],[[0.,1.],[1.,1.],[0.,0.]])
        self.faces = np.array([[0,1,2],[0,2,3]])

    def test_edge_and_vertex(self):
        vertices = np.array(patch(0.))
        self.assertEqual([len(h) if h is not None else -1 for h in raster(self.grid,vertices,self.faces)],
                         [1,1,1,-1,-1,1])
        fan = np.array([[4,i,(i+1)%4] for i in range(4)])
        lifted = np.vstack((vertices,[0.,0.,.1]))
        hit = raster(self.grid,lifted,fan)[1]
        self.assertEqual(len(hit),1)
        self.assertAlmostEqual(hit[0].z,.1)
        fan[1] = fan[1,::-1]
        self.assertIsNone(raster(self.grid,lifted,fan)[1])
        self.assertIsNone(raster(self.grid,lifted,fan[:3])[1])

    def test_tangent_coincident_and_clear(self):
        tangent = np.array([[-1.,0.,0.],[1.,0.,0.],[0.,1.,0.],[0.,1.,.5]])
        self.assertIsNone(raster(self.grid,tangent,np.array([[0,1,2],[1,0,3]]))[1])
        flat = np.array([[-1.,-1.,0.],[1.,1.,0.],[0.,0.,3.]])
        hits = raster(self.grid,flat,np.array([[0,1,2]]))
        self.assertIsNone(hits[1])
        self.assertEqual(hits[2],[])
        faces = np.vstack((self.faces,self.faces+4))
        for delta in (0.,1.e-7,1.e-4):
            layers = np.array(patch(0.)+patch(delta))
            hits = raster(self.grid,layers,faces)[0]
            if delta<1.e-6:
                self.assertIsNone(hits)
            else:
                self.assertEqual(len(hits),2)

    def test_fold_and_inequality(self):
        faces = np.vstack((self.faces,self.faces[:,::-1]+4,self.faces+8))
        sheets = np.array(patch(.9)+patch(2.)+patch(3.1))
        cloth = raster(self.grid,sheets,faces)[0]
        self.assertEqual([h.sign for h in cloth],[1,-1,1])
        def box(start,end):
            return [Hit(start,0,-1,()),Hit(end,1,1,())]
        def test(upper,section=cloth):
            return measure(box(-2.,0.),box(upper,9.),section,faces.tolist(),1.,(.5,.5),.001)
        self.assertAlmostEqual(test(3.996).slack,0.)
        self.assertLess(test(3.5).slack,0.)
        self.assertGreater(test(4.5).slack,0.)
        self.assertAlmostEqual(test(2.5).required,2.997)
        self.assertAlmostEqual(test(1.5).required,1.998)
        self.assertEqual(test(.9),"touching")
        self.assertEqual(test(-1.),"blocked")
        self.assertEqual(test(4.,[]).required,0.)
        self.assertEqual(test(4.,None),"ambiguous")
        self.assertEqual(test(4.,cloth*5),"crowded")
        neighbor = cloth[0]._replace(face=1-cloth[0].face,z=1.1)
        self.assertAlmostEqual(test(2.,[cloth[0],neighbor]).required,1.998)
        chain = [p._replace(face=i) for i,p in enumerate(cloth)]
        self.assertEqual(independent(chain,[[0,1,2],[0,4,5],[1,6,7]]),(1,2))

    def test_random(self):
        rng = np.random.default_rng(133)
        grid = Grid(np.linspace(-1.,1.,13),np.linspace(-1.,1.,11),rng.random((33,2)))
        for _ in range(4):
            vertices = rng.normal(size=(240,3))
            faces = np.arange(240).reshape(-1,3)
            groups = raster(grid,vertices,faces)
            for point,hits in zip(grid.xy,groups):
                self.assertIsNotNone(hits)
                verify(point,[(vertices,faces)],[hits])


if __name__=="__main__":
    unittest.main()
