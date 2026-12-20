"""Validate the exchange in an empty Maya scene with stock AbcImport."""
from array import array
import math

from maya import cmds
from maya.api import OpenMaya as om
from maya.api import OpenMayaAnim as oma

from .abc_stream import sample_times, verify_times


def _check_layout(fn, mesh):
    counts,vertices = fn.getVertices()
    if array("I",counts)!=mesh.counts or array("I",vertices)!=mesh.corners:
        raise ValueError("Polygon order changed during Alembic import")
    if fn.numVertices != mesh.vertex_count:
        raise ValueError("Vertex count changed during Alembic import")
    if not mesh.uv:
        if any(fn.numUVs(name) for name in fn.getUVSetNames()):
            raise ValueError("Unexpected UVs on an unmapped mesh")
        return
    if mesh.uv_set not in fn.getUVSetNames():
        raise ValueError("Alembic import lost the named UV set")
    sizes,ids = fn.getAssignedUVs(mesh.uv_set)
    u,v = fn.getUVs(mesh.uv_set)
    if array("I",sizes)!=mesh.counts or array("I",ids)!=mesh.uv_ids:
        raise ValueError("UV seam or indexing changed during Alembic import")
    if array("f",(x for pair in zip(u,v) for x in pair))!=mesh.uv:
        raise ValueError("UV values changed during Alembic import")


def _extent(fn, space, expected):
    points = fn.getPoints(space)
    if 3*len(points)!=len(expected):
        raise ValueError("Wrong point count on imported mesh")
    worst = 0.0
    worst_id = 0
    for i,p in enumerate(points):
        j = 3*i
        x,y,z = p.x*0.01-expected[j], p.y*0.01-expected[j+1], p.z*0.01-expected[j+2]
        error = x*x+y*y+z*z
        if not math.isfinite(error):
            raise ValueError("Non-finite position on imported mesh")
        if error>worst:
            worst,worst_id = error,i
    return math.sqrt(worst)*1000,worst_id


def _transform(path, frame, space):
    actual = path.inclusiveMatrix()
    expected = frame.matrix if space=="object" else list(om.MMatrix())
    error = 0.0
    for k,x in enumerate(actual):
        delta = abs(x*(0.01 if 12<=k<15 else 1.0)-expected[k])
        if not math.isfinite(delta):
            raise ValueError("Invalid imported transform")
        error = max(error,delta)
    if error>1e-6:
        raise ValueError("Imported parent transform differs from the source at frame {}".format(frame.frame))
    return error


def _record(path, seq, frame, space, tolerance_mm):
    fn = om.MFnMesh(path)
    _check_layout(fn,seq.mesh)
    matrix = _transform(path,frame,space)
    expected = frame.world()
    distance,vertex = _extent(fn,om.MSpace.kWorld,expected)
    local,local_id = _extent(fn,om.MSpace.kObject,frame.xyz if space=="object" else expected)
    if max(distance,local)>tolerance_mm:
        raise ValueError("Frame {} vertex {} exceeds the {} mm exchange tolerance".format(
            frame.frame,vertex if distance>=local else local_id,tolerance_mm))
    triangles = array("I",fn.getTriangleOffsets()[1])
    same = triangles==frame.triangles
    record = dict(frame=frame.frame,worldErrorMm=distance,objectErrorMm=local,vertex=vertex,
                  matrixError=matrix,matchingTriangleOffsets=same)
    contact = frame.info["contact"]
    record["sourceContact"] = contact["state"]
    if same and contact["state"] in ("clear","adjusted"):
        # Moving every vertex by at most epsilon moves every barycentric
        # combination by at most epsilon for the same ordered triangles.
        lower = min(body["display"]["lowerMm"] for body in contact["bodies"])-distance
        record["gapLowerMm"] = max(0.0,lower)
        record["requiredGapMm"] = contact["gapMm"]
        if lower<contact["gapMm"]:
            raise ValueError("Frame {} loses the source clearance bound after rounding".format(frame.frame))
    return record


def verify(name, seq, space, reference, progress, tolerance_mm):
    verify_times(name,seq,space,reference)
    cmds.file(new=True,force=True)
    if any("PyrrhaMaya" in item for item in (cmds.pluginInfo(q=True,listPlugins=True) or [])):
        raise RuntimeError("Use an independent Maya process without the Pyrrha plug-in")
    cmds.currentUnit(linear="cm")
    if cmds.upAxis(q=True,axis=True)!="y":
        cmds.upAxis(axis="y",rotateView=False)
    cmds.loadPlugin("AbcImport",quiet=True)
    cmds.AbcImport(name,mode="import")
    shapes = cmds.ls(type="mesh",long=True) or []
    if len(shapes)!=1:
        raise ValueError("Expected one mesh after Alembic import")
    path = om.MSelectionList().add(shapes[0]).getDagPath(0)
    times = sample_times(seq,reference)
    results = []
    for i,t in enumerate(times):
        progress("read",i,len(times),t,reference)
        oma.MAnimControl.setCurrentTime(om.MTime(t/seq.info["fps"],om.MTime.kSeconds))
        frame = seq.bind_pose() if reference else seq.frame(t)
        results.append(_record(path,seq,frame,space,tolerance_mm))
    cmds.file(new=True,force=True)
    return results
