"""Validate correspondence and UV seams before running an expensive physics solve."""
from maya import cmds
from maya.api import OpenMaya as om

from fixture import run
from hem_rig import build, dag
from hem_metrics import separation_mm
from refine import test_refinement
from graded import altitude,check_map,test_patterns


def joints():
    return [om.MMatrix(cmds.getAttr(j+".worldMatrix[0]")) for j in ("Pelvis", "Spine")]


def test(project):
    from pyrrha_physics import scene
    test_refinement()
    test_patterns()
    samples = {}
    for n in (1, 2, 4, 10):
        graded = n==10
        rig = build(segments=n,minimum_mm=1.2 if graded else 0)
        info = scene.validate(physics=True)
        ref = rig["refinement"]
        if graded:
            from pyrrha_physics import resolution
            assessment = resolution.inspect()
            assert assessment["count"] == 0 and 1.199 < assessment["minimumMm"] < 1.201, assessment
            assert info["triangles"]==len(ref.faces) and 60000<info["vertices"]<77000,info
            assert check_map(ref)==120
            points = rig["points"]
            minimum = 10*min(altitude([points[j] for j in t]) for t in ref.faces)
            assert minimum>=1.2-1e-6,minimum
            print("Graded",ref.stats,minimum)
        else:
            assert info["triangles"] == 1528*n*n
        assert info["vertices"]==len(ref.parents)
        assert rig["hem"] == [42,43]
        fn = om.MFnMesh(dag(rig["shape"]))
        _, triangles = fn.getVertices()
        assert list(triangles) == [v for face in ref.faces for v in face]
        uv = fn.getUVs()
        assert len(uv[0]) == len(uv[1]) > fn.numVertices
        counts, ids = fn.getAssignedUVs()
        assert len(ids) == sum(counts) == len(ref.faces)*3
        assert all(0 <= x <= 1 for axis in uv for x in axis)
        peak = rest = analytic = 0
        inverse_bind = [matrix.inverse() for matrix in joints()]
        weight = []
        for _, y, _ in rig["points"][:ref.size]:
            s = min(1,max(0,(y-96)/32))
            weight.append(s*s*(3-2*s))
        interpolated = ref.scalars(weight)
        for frame in (0, 20, 60, 85, 120):
            cmds.currentTime(frame)
            points = [tuple(p)[:3] for p in om.MFnMesh(dag(rig["shape"])).getPoints(om.MSpace.kWorld)]
            if n==1:
                samples[frame] = points
            assert points[:ref.size] == samples[frame], frame
            predicted = ref.vectors(samples[frame])
            diff = max(separation_mm(a,b)/100 for a,b in zip(predicted,points))
            if not frame:
                rest = diff
                assert rest < 0.001
            peak = max(diff,peak)
            # LBS of the barycentric point is bilinear in point and weight.
            # Compare to a second implementation with explicit joint matrices.
            a,b = [bind*world for bind,world in zip(inverse_bind,joints())]
            for p,w,actual in zip(rig["points"],interpolated,points):
                x,y = om.MPoint(*p)*a, om.MPoint(*p)*b
                exact = [(1-w)*x[j]+w*y[j] for j in range(3)]
                analytic = max(analytic,separation_mm(actual,exact)/100)
        print("Segments, vertices, triangles, topology, rest and animated peak in mm",
              n,info["vertices"],info["triangles"],info["topologyHash"],rest,peak)
        print("Independent LBS error in mm", analytic)
        assert analytic < 0.0003


if __name__=="__main__":
    run(test)
