"""Read-only checks for Maya display assets, distinct from solver input comparisons."""
from array import array
from hashlib import sha256
import math

from maya import cmds
from maya.api import OpenMaya as om
from maya.api import OpenMayaAnim as oma

from .display_scan import shape
from .i18n import tr


def _groups(ids):
    # A shared ID means equality of assignments, independent of ID numbering.
    first = {}
    return tuple(first.setdefault(v,i) if v>=0 else -1 for i,v in enumerate(ids))


def _corners(sizes, counts, ids):
    if len(counts)==0 and len(ids)==0:
        return [-1]*sum(sizes)
    if len(sizes)!=len(counts) or sum(counts)!=len(ids):
        raise ValueError(tr("面角数据不完整。"))
    out, offset = [], 0
    for size, n in zip(sizes,counts):
        if n==0:
            out.extend([-1]*size)
        elif n==size:
            out.extend(ids[offset:offset+n])
            offset += n
        else:
            raise ValueError(tr("面角数据不完整。"))
    return out


def uv_set(u, v, ids):
    if (len(u)!=len(v) or any(i < -1 or i>=len(u) for i in ids)
            or not all(math.isfinite(x) for channel in (u,v) for x in channel)):
        raise ValueError(tr("UV 数值或编号无效。"))
    return dict(count=len(u), groups=_groups(ids),
                values=tuple(None if i<0 else (u[i],v[i]) for i in ids))


def _uv(mesh, sizes, name):
    u,v = mesh.getUVs(name)
    ids = _corners(sizes,*mesh.getAssignedUVs(name))
    return uv_set(u,v,ids)


def _materials(path):
    groups, ids = om.MFnMesh(path).getConnectedShaders(path.instanceNumber())
    names = []
    for group in groups:
        sg = om.MFnDependencyNode(group).name()
        shaders = cmds.listConnections(sg+".surfaceShader",source=True,destination=False) or []
        names.append((sg,tuple(sorted(shaders))))
    return tuple(names[i] if i>=0 else None for i in ids)


def _skin(mesh, path):
    records = []
    skins = cmds.ls(cmds.listHistory(mesh, pruneDagObjects=True) or [], type="skinCluster") or []
    for name in skins:
        fn = oma.MFnSkinCluster(om.MSelectionList().add(name).getDependNode(0))
        if path.node() not in fn.getOutputGeometry():
            raise ValueError(tr("无法核对这条间接蒙皮连接。"))
        components = om.MFnSingleIndexedComponent()
        all_points = components.create(om.MFn.kMeshVertComponent)
        components.setCompleteData(om.MFnMesh(path).numVertices)
        weights, count = fn.getWeights(path, all_points)
        joints = [(p.fullPathName(), fn.indexForInfluenceObject(p)) for p in fn.influenceObjects()]
        matrices = tuple(tuple(cmds.getAttr("{}.bindPreMatrix[{}]".format(name,i))) for _,i in joints)
        if count!=len(joints) or len(weights)!=count*om.MFnMesh(path).numVertices:
            raise ValueError(tr("无法核对这条间接蒙皮连接。"))
        digest = sha256(array("d",weights).tobytes())
        digest.update(array("d",fn.getBlendWeights(path,all_points)).tobytes())
        records.append((name, cmds.getAttr(name+".skinningMethod"), tuple(joints), matrices,
                        tuple(cmds.getAttr(name+".geomMatrix")), digest.hexdigest()))
    return tuple(records)


def snapshot(node, skin=False, points=False):
    """Record ordered polygons, split relations, shading and optional pose/skin state."""
    name = shape(node)
    path = om.MSelectionList().add(name).getDagPath(0)
    mesh = om.MFnMesh(path)
    counts, corners = (tuple(x) for x in mesh.getVertices())
    normals = _corners(counts,*mesh.getNormalIds())
    locked = {n for n in set(normals) if n>=0 and mesh.isNormalLocked(n)}
    data = dict(name=name, vertices=mesh.numVertices, counts=counts, corners=corners,
                uv={s:_uv(mesh,counts,s) for s in mesh.getUVSetNames()},
                active=mesh.currentUVSetName(), normals=_groups(normals),
                locks=tuple(i in locked for i in normals),
                hard=tuple(sorted(tuple(sorted(mesh.getEdgeVertices(e))) for e in range(mesh.numEdges)
                                  if not mesh.isEdgeSmooth(e))),
                materials=_materials(path))
    if skin:
        data["skin"] = _skin(name,path)
    if points:
        data["xyz"] = tuple((p.x,p.y,p.z) for p in mesh.getPoints(om.MSpace.kWorld))
        if not all(math.isfinite(x) for p in data["xyz"] for x in p):
            raise ValueError(tr("点位含无效数值。"))
    return data


def _where(source, offset):
    for f, n in enumerate(source["counts"]):
        if offset<n:
            return dict(face=f, corner=offset)
        offset -= n
    return {}


def _first(left,right):
    return next((i for i,(x,y) in enumerate(zip(left,right)) if x!=y),min(len(left),len(right)))


def _uv_diff(source, name, a, b, tolerance):
    if a["groups"]!=b["groups"]:
        i = _first(a["groups"],b["groups"])
        yield dict(kind="seam", uv=name, **_where(source,i))
    errors = []
    for i,(x,y) in enumerate(zip(a["values"],b["values"])):
        if x is None or y is None:
            if x!=y:
                yield dict(kind="assignment", uv=name, **_where(source,i))
                break
            continue
        error = max(abs(x[0]-y[0]), abs(x[1]-y[1]))
        if error > tolerance:
            errors.append((error,i))
    if errors:
        yield dict(kind="uv", uv=name, count=len(errors), error=max(errors)[0], **_where(source,errors[0][1]))


def differences(source, other, tolerance=1.e-6, point_mm=.01):
    """Return the first location per type of difference. Empty means the requested fields match."""
    if not math.isfinite(tolerance) or not math.isfinite(point_mm) or min(tolerance,point_mm)<0:
        raise ValueError(tr("请检查误差限值。"))
    errors = []
    if source["vertices"] != other["vertices"]:
        return [dict(kind="vertices")]
    if source["counts"] != other["counts"]:
        return [dict(kind="polygons",face=_first(source["counts"],other["counts"]))]
    if source["corners"] != other["corners"]:
        return [dict(kind="order",**_where(source,_first(source["corners"],other["corners"])))]
    for key in ("active", "skin"):
        if key in source and source[key]!=other.get(key):
            errors.append(dict(kind=key))
    for name in sorted(set(source["uv"]) | set(other["uv"])):
        if name not in source["uv"] or name not in other["uv"]:
            errors.append(dict(kind="set",uv=name))
            continue
        errors.extend(_uv_diff(source,name,source["uv"][name],other["uv"][name],tolerance))
    for key in ("normals","locks"):
        if source[key]!=other[key]:
            errors.append(dict(kind=key, **_where(source,_first(source[key],other[key]))))
    if source["hard"]!=other["hard"]:
        edge = min(set(source["hard"]).symmetric_difference(other["hard"]))
        errors.append(dict(kind="edge",edge=edge))
    if source["materials"]!=other["materials"]:
        a,b = source["materials"],other["materials"]
        n = sum(x!=y for x,y in zip(a,b))+abs(len(a)-len(b))
        errors.append(dict(kind="material", face=_first(a,b), count=n))
    if "xyz" in source:
        if len(other.get("xyz",())) != len(source["xyz"]):
            raise ValueError(tr("面角数据不完整。"))
        e, i = max((10*math.sqrt(sum((x-y)**2 for x,y in zip(p,q))), k)
                   for k,(p,q) in enumerate(zip(source["xyz"],other["xyz"])))
        if not math.isfinite(e) or e>point_mm:
            errors.append(dict(kind="points", vertex=i, mm=e))
    return errors


def mesh_at(name, frame):
    path = om.MSelectionList().add(name).getDagPath(0)
    ctx = om.MDGContext(om.MTime(frame,om.MTime.uiUnit()))
    fn = om.MFnDependencyNode(path.node())
    data = fn.findPlug("outMesh",False).asMObject(ctx)
    matrix = fn.findPlug("worldMatrix",False).elementByLogicalIndex(path.instanceNumber())
    return om.MFnMesh(data), om.MFnMatrixData(matrix.asMObject(ctx)).matrix()


def _validate_sample(seq, sample, name, uv):
    mesh, matrix = mesh_at(name,sample.frame)
    counts, corners = mesh.getVertices()
    data = seq.mesh
    if (mesh.numVertices!=data.vertex_count or list(counts)!=list(data.counts)
            or list(corners)!=list(data.corners)):
        raise ValueError(tr("F{} 的面角顺序与序列不符。").format(sample.frame))
    if list(mesh.getTriangleOffsets()[1])!=list(sample.triangles):
        raise ValueError(tr("F{} 的三角形面角与序列不符。").format(sample.frame))
    if uv is not None:
        if data.uv_set not in mesh.getUVSetNames():
            raise ValueError(tr("缺少 UV 集 {}。").format(data.uv_set))
        actual = _uv(mesh,counts,data.uv_set)
        diff = next(_uv_diff(dict(counts=counts),data.uv_set,uv,actual,1.e-6),None)
        if diff:
            raise ValueError(tr("F{} 的 {} 与序列不符，面 {}，面角 {}。").format(
                sample.frame,data.uv_set,diff["face"],diff["corner"]))
    world = array("d")
    for point in mesh.getPoints(om.MSpace.kObject):
        p = point*matrix
        world.extend((p.x*.01,p.y*.01,p.z*.01))
    return world


def _by_id(uid):
    nodes = cmds.ls(uid,long=True,allPaths=True,type="mesh") or []
    if len(nodes)!=1 or cmds.ls(nodes[0],uuid=True)!=[uid]:
        raise ValueError(tr("找不到唯一的原场景网格。请打开导出时的场景。"))
    return nodes[0]


def readback(path, tolerance_mm=.01, frames=None, progress=None):
    """Compare every stored sample with its live DAG source, leaving time and selection untouched."""
    from pyrrha_sequence import NO_UV, Sequence
    from pyrrha_sequence.measure import PointCheck

    seq = Sequence(path,verify=False)
    info, data = seq.info, seq.mesh
    if frames is not None and frames!=(info["startFrame"],info["endFrame"]):
        raise ValueError(tr("序列帧范围与请求不符。"))
    if abs(om.MTime(1.,om.MTime.kSeconds).asUnits(om.MTime.uiUnit())-info["fps"])>1.e-6:
        raise ValueError(tr("场景与序列帧率不同。"))
    uv = None
    if data.uv_set:
        ids = [-1 if i==NO_UV else i for i in data.uv_ids]
        uv = uv_set(data.uv[::2],data.uv[1::2],ids)
    check = PointCheck(tolerance_mm)
    total = info["sampleCount"]
    result = _by_id(info["target"]["resultId"])
    bind = seq.bind_pose()
    if bind:
        name = _by_id(info["target"]["inputId"])
        check.add(bind,_validate_sample(seq,bind,name,uv))
    for t in seq.frames:
        if progress:
            progress(check.frames,total)
        sample = seq.frame(t)
        check.add(sample,_validate_sample(seq,sample,result,uv))
    return dict(check.result(), uv=data.uv_set, shape=result, start=info["startFrame"],
                end=info["endFrame"], bind=bind.frame if bind else None, space=info["space"])
