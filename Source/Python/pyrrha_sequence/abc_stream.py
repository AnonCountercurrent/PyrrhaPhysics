"""Ogawa writer for the Alembic/Imath bindings bundled with Maya 2022."""
from array import array
import math

from alembic import Abc, AbcGeom as geom, AbcCoreAbstract as core
import imath


def _integers(values, unsigned=False):
    data = (imath.UnsignedIntArray if unsigned else imath.IntArray)(len(values))
    for index,value in enumerate(values):
        data[index] = value
    return data


def _winding(counts):
    """Maya's importer reverses face corners. Vertex array order stays fixed."""
    start = 0
    for count in counts:
        yield from range(start+count-1, start-1, -1)
        start += count


def _layout(mesh, schema):
    order = array("I", _winding(mesh.counts))
    counts = _integers(mesh.counts)
    indices = _integers(array("I", (mesh.corners[i] for i in order)))
    uv = None
    if mesh.uv:
        values = imath.V2fArray(len(mesh.uv)//2)
        for i in range(len(values)):
            values[i] = imath.V2f(mesh.uv[2*i],mesh.uv[2*i+1])
        ids = _integers(array("I", (mesh.uv_ids[i] for i in order)),unsigned=True)
        uv = geom.OV2fGeomParamSample(values,ids,geom.GeometryScope.kFacevaryingScope)
        schema.setUVSourceName(mesh.uv_set)
    return counts,indices,uv


def _transform(matrix):
    mat = imath.M44d()
    for r in range(4):
        for c in range(4):
            mat[r][c] = matrix[r*4+c] * (100 if r==3 and c<3 else 1)
    value = geom.XformSample()
    value.setMatrix(mat)
    return value


def _positions(xyz):
    points = imath.V3fArray(len(xyz)//3)
    for i in range(len(points)):
        j = 3*i
        points[i] = imath.V3f(xyz[j]*100,xyz[j+1]*100,xyz[j+2]*100)
    return points


def sample_times(seq, reference):
    return [seq.info["bindFrame"]] if reference else seq.frames


def write(name, seq, space, reference, progress):
    times = sample_times(seq,reference)
    fps = seq.info["fps"]
    sampling = core.TimeSampling(1.0/fps,times[0]/fps)
    archive = Abc.OArchive(name,True)
    root = geom.OXform(archive.getTop(),"Garment")
    model = geom.OPolyMesh(root,"GarmentShape")
    transform = root.getSchema()
    if space=="object":
        transform.setTimeSampling(sampling)
    else:
        transform.set(geom.XformSample())
    schema = model.getSchema()
    schema.setTimeSampling(sampling)
    counts,indices,uv = _layout(seq.mesh,schema)
    for i,t in enumerate(times):
        progress("write",i,len(times),t,reference)
        frame = seq.bind_pose() if reference else seq.frame(t)
        if space=="object":
            transform.set(_transform(frame.matrix))
        xyz = frame.xyz if space=="object" else frame.world()
        positions = _positions(xyz)
        if i==0:
            args = (positions,indices,counts)
            sample = geom.OPolyMeshSchemaSample(*args) if uv is None else geom.OPolyMeshSchemaSample(*args,uv)
        else:
            sample = geom.OPolyMeshSchemaSample(positions)
        schema.set(sample)


def _check_times(schema, times, fps):
    if schema.getNumSamples()!=len(times):
        raise ValueError("Alembic sample count changed")
    clock = schema.getTimeSampling()
    for i,t in enumerate(times):
        at = clock.getSampleTime(i)
        if not math.isfinite(at) or abs(at*fps-t)>1e-6:
            raise ValueError("Wrong Alembic sample time at frame {}".format(t))


def verify_times(name, seq, space, reference):
    archive = Abc.IArchive(name)
    top = archive.getTop()
    root = geom.IXform(top,"Garment")
    model = geom.IPolyMesh(root,"GarmentShape")
    if top.getNumChildren()!=1 or root.getNumChildren()!=1 or model.getNumChildren()!=0:
        raise ValueError("Unexpected Alembic hierarchy")
    times = sample_times(seq,reference)
    _check_times(model.getSchema(), times, seq.info["fps"])
    if space=="object":
        _check_times(root.getSchema(), times, seq.info["fps"])
