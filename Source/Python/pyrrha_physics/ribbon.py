"""Rest-length preview and reversible authoring of ordinary constraints on a strip."""
from bisect import bisect_left, bisect_right
import json
import math
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om

from . import scene
from .i18n import tr
from .material_strip import Strip, _digest, _invalid


def schedule(lo,hi,groups=1,release=None,pickup=None,reverse=True):
    """Generate non-overlapping intervals. release=(first onset, last onset, fade duration)."""
    fail = tr("请检查弧长范围、段数和接力帧。")
    if type(groups) is not int or not 1<=groups<=256 or not 0<=lo<hi<=1:
        raise ValueError(fail)
    if release:
        first,last,fade = release
        if not first<=last or fade<=0 or any(type(t) is not int for t in release):
            raise ValueError(fail)
        if groups==1 and first!=last:
            raise ValueError(fail)
    if pickup:
        if (pickup[0]>=pickup[1] or any(type(t) is not int for t in pickup)
                or (release and pickup[1]>first)):
            raise ValueError(fail)
    cuts = [lo]+[lo+(hi-lo)*i/groups for i in range(1,groups)]+[hi]
    result = []
    for i in range(groups):
        keys = [] if not pickup else [(pickup[0],0.),(pickup[1],1.)]
        if release:
            pos = (groups-1-i if reverse else i)/max(1,groups-1)
            t = round(first+pos*(last-first))
            if not keys or t>keys[-1][0]:
                keys.append((t,1.))
            keys.append((t+fade,0.))
        result.append((cuts[i],cuts[i+1],tuple(keys)))
    return result


def _coverage(strip):
    channels = scene.constraints(strip.cloth)
    if cmds.getAttr(strip.cloth+".followTopology"):
        channels.append(strip.cloth)
    occupied = set()
    for node in channels:
        key = ".followWeights" if node==strip.cloth else ".weights"
        values = cmds.getAttr(node+key) or []
        occupied.update(i for i,v in enumerate(values) if v>0)
    return channels, occupied


def target_name(name):
    nodes = cmds.ls(name,long=True,allPaths=True) if name else []
    if len(nodes or [])!=1 or not cmds.objectType(nodes[0],isAType="transform"):
        raise ValueError(tr("请指定单个未实例化的目标变换。"))
    path = om.MSelectionList().add(nodes[0]).getDagPath(0)
    if path.isInstanced():
        _invalid()
    return nodes[0]


def preview(strip,target,intervals,kind="attach",transition_mm=0.,edge_weight=1.,approach=None):
    """Resolve material intervals to rows. Merge identical curves and count existing map overlaps."""
    info = strip.meta
    stamp = cmds.currentTime(query=True)
    if kind not in ("grab","attach") or not info["start"]<=stamp<=info["end"] or not intervals:
        raise ValueError(tr("请选择解算区间内的绑定时刻。"))
    target = target_name(target)
    existing, occupied = _coverage(strip)
    if not 0<=edge_weight<=1 or not math.isfinite(transition_mm) or transition_mm<0:
        raise ValueError(tr("请检查过渡宽度和边缘权重。"))
    assigned, grouped, ranges = {}, {}, []
    previous = 0.
    for lo,hi,keys in sorted(intervals):
        first,stop = strip.region(lo,hi)
        curve = tuple((t,v) for t,v in keys)
        times = [k[0] for k in curve]
        if (any(type(t) is not int or not info["start"]<=t<=info["end"] or not 0<=v<=1 for t,v in curve)
                or times!=sorted(set(times)) or (curve and not any(v for t,v in curve))):
            raise ValueError(tr("强度曲线必须位于解算区间内且帧号递增。"))
        if (lo<previous or first>=stop or transition_mm>(hi-lo)*strip.mm[-1]
                or not any(v not in strip.fixed for row in strip.rows[first:stop] for v in row)):
            raise ValueError(tr("分段重叠、过窄或仅包含固定点。请调整范围或减少段数。"))
        previous = hi
        ranges.append((lo,hi,curve))
        channel = grouped.setdefault(curve,dict(keys=curve,weights={},regions=[]))
        channel["regions"].append(dict(lo=lo,hi=hi,first=first,last=stop-1,beginMm=strip.mm[first],
                                       endMm=strip.mm[min(stop,len(strip.mm)-1)]))
        for i in range(first,stop):
            assigned[i] = [(curve,1.)]
    if transition_mm:
        for (_,hi,left),(lo,_,right) in zip(ranges,ranges[1:]):
            if left==right or abs(hi-lo)>1.e-10:
                continue
            boundary = hi*strip.mm[-1]
            start = bisect_left(strip.mm,boundary-transition_mm/2.)
            stop = bisect_right(strip.mm,boundary+transition_mm/2.)
            for i in range(start,stop):
                t = .5+(strip.mm[i]-boundary)/transition_mm
                assigned[i] = [(left,1.-t),(right,t)]
    claimed, mixed = set(), set()
    for i,contributions in sorted(assigned.items()):
        for v in strip.rows[i]:
            if v in strip.fixed:
                continue
            scale = 1.-(1.-edge_weight)*abs(2.*strip.width[v]-1.)
            for curve,alpha in contributions:
                value = min(1.,scale*alpha)
                if value>1.e-8:
                    grouped[curve]["weights"][v] = value
                    if v in claimed:
                        mixed.add(v)
                    claimed.add(v)
    for channel in grouped.values():
        channel["vertices"] = sorted(channel["weights"])
        if not channel["vertices"]:
            raise ValueError(tr("分段重叠、过窄或仅包含固定点。请调整范围或减少段数。"))
    if len(grouped)+len(existing)>256:
        raise ValueError(tr("加入后会超过 256 个驱动通道。"))
    # Binding is taken from the actual displayed positions, including a mounted cache.
    mesh = om.MFnMesh(om.MSelectionList().add(info["result"]).getDagPath(0))
    points = mesh.getPoints(om.MSpace.kWorld)
    return dict(cloth=strip.cloth,edge=strip.rows[0],stripKey=strip.fingerprint,frame=stamp,
                target=target,targetId=cmds.ls(target,uuid=True)[0],kind=kind,intervals=intervals,
                binding=_digest([cmds.getAttr(target+".worldMatrix[0]"),
                                 [tuple(points[v]) for v in sorted(claimed)]]),
                channels=list(grouped.values()),existing=len(existing),points=len(claimed),
                overlap=sorted(claimed & occupied),mixed=sorted(mixed),
                transitionMm=transition_mm,edgeWeight=edge_weight,approach=approach,
                exposure=exposure(strip,sorted(claimed),*approach) if approach else None)


def _key(node,curve):
    attr = node+".strength"
    if not curve:
        cmds.setAttr(attr,1.)
        return
    for t,v in curve:
        cmds.setKeyframe(attr,time=t,value=v)
    cmds.keyTangent(attr,edit=True,lock=False)
    cmds.keyTangent(attr,edit=True,inTangentType="linear",outTangentType="linear")
    for t,v in curve:
        if abs(cmds.getAttr(attr,time=t)-v)>1.e-6:
            raise RuntimeError(tr("强度关键帧写入失败。"))


def _component(shape,vertices):
    fn = om.MFnSingleIndexedComponent()
    comp = fn.create(om.MFn.kMeshVertComponent)
    fn.addElements(vertices)
    path = om.MSelectionList().add(shape).getDagPath(0)
    return om.MSelectionList().add((path,comp))


def apply(plan):
    """Create native Attach or Grab channels with one undo item. Never replace existing curves."""
    strip = Strip(plan["cloth"],plan["edge"])
    fresh = preview(strip,plan["target"],plan["intervals"],plan["kind"],plan["transitionMm"],
                    plan["edgeWeight"],plan["approach"])
    if not cmds.undoInfo(q=True,state=True) or fresh!=plan:
        raise ValueError(tr("请启用撤销并重新预览。绑定时刻、几何或通道可能已变。"))
    if fresh["exposure"] and fresh["exposure"]["hits"]:
        raise ValueError(tr("抓取范围有遮挡，请换到外露位置或调整帧。"))
    title = "Pyrrha ribbon "+uuid4().hex[:8]
    built = []
    selection = om.MGlobal.getActiveSelectionList()
    cmds.undoInfo(openChunk=True,chunkName=title)
    try:
        try:
            for block in plan["channels"]:
                om.MGlobal.setActiveSelectionList(_component(strip.meta["result"],block["vertices"]))
                node = cmds.pyrCreateConstraint(kind=plan["kind"],cloth=strip.cloth)
                cmds.pyrPickTarget(constraint=node,target=plan["target"])
                index = block["regions"][0]["first"]
                node = cmds.rename(node,"pyrBand_{:03d}_{}".format(index,plan["kind"])+"#")
                if any(w!=1. for w in block["weights"].values()):
                    values = [block["weights"].get(v,0.) for v in range(strip.meta["vertices"])]
                    cmds.setAttr(node+".weights",values,type="doubleArray")
                _key(node,block["keys"])
                record = dict(version=1,edge=plan["edge"],restFrame=strip.rest,lengthMm=strip.mm[-1],
                              ranges=block["regions"],stripKey=strip.fingerprint,
                              transitionMm=plan["transitionMm"],edgeWeight=plan["edgeWeight"])
                cmds.addAttr(node,longName="pyrrhaBand",dataType="string")
                cmds.setAttr(node+".pyrrhaBand",json.dumps(record,allow_nan=False),type="string",lock=True)
                built.append(node)
            cmds.pyrValidate(cloth=strip.cloth,physics=True)
        finally:
            cmds.undoInfo(closeChunk=True)
    except Exception:
        if cmds.undoInfo(q=True,undoName=True)==title:
            cmds.undo()
        raise
    finally:
        om.MGlobal.setActiveSelectionList(selection)
    return built


def exposure(strip,vertices,reach_mm,side=1):
    """Cast finite rays from the live material towards the approach side at this frame."""
    from .wrap_scene import source
    if side not in (-1,1) or not math.isfinite(reach_mm) or not .1<=reach_mm<=10000:
        raise ValueError(tr("请检查接近方向与探测长度。"))
    status = cmds.getAttr(scene.cache_for(strip.cloth)+".outStatus")
    if cmds.currentTime(q=True)!=strip.rest and status!="cache":
        raise ValueError(tr("请挂载首次松手后的有效缓存，再检查这一帧。"))
    names = [strip.meta["result"]]+[source(node,"inMesh") for node in scene.colliders(active_only=True)]
    if None in names:
        raise ValueError(tr("无法读取碰撞面。"))
    meshes = [om.MFnMesh(om.MSelectionList().add(n).getDagPath(0)) for n in names]
    params = om.MFnMesh.autoUniformGridParams()
    space = om.MSpace.kWorld
    points = meshes[0].getPoints(space)
    hits = []
    for v in vertices:
        normal = meshes[0].getVertexNormal(v,True,space)
        if not math.isfinite(normal.length()) or normal.length()<1.e-6:
            _invalid()
        ray = normal.normal()*side
        start = om.MFloatPoint(points[v]+ray*.001)
        best = None
        for n,mesh in zip(names,meshes):
            hit = mesh.closestIntersection(start,om.MFloatVector(ray),space,
                                           reach_mm*.1-.001,False,accelParams=params)
            if hit and hit[2]>=0 and hit[1]>=0 and (best is None or hit[1]<best[0]):
                best = (hit[1],n,hit[2])
        if best is not None:
            hits.append(dict(vertex=v,mesh=best[1],face=best[2],mm=10*best[0]+.01))
    return dict(frame=cmds.currentTime(q=True),status=status,points=len(vertices),
                reachMm=reach_mm,side=side,hits=hits,surfaces=names)


def retime(node,onset,off):
    """Edit just the linear release of a generated band. Preserve its original bind and pickup."""
    from .grip import editable_strength
    attr = editable_strength(node)
    owners = cmds.listConnections(node+".cloth",s=True,d=False,type="pyrCloth") or []
    if len(owners)!=1 or not cmds.attributeQuery("pyrrhaBand",node=node,exists=True):
        raise ValueError(tr("请选择已生成的长带通道。"))
    info = scene.validation_info(cmds.pyrValidate(cloth=owners[0]))
    times = cmds.keyframe(attr,q=True,timeChange=True) or []
    values = cmds.keyframe(attr,q=True,valueChange=True) or []
    if times:
        tangents = cmds.keyTangent(attr,q=True,outTangentType=True)
        if (len(times) not in (2,4) or values not in ([1.,0.],[0.,1.,1.,0.])
                or any(t!="linear" for t in tangents) or any(t!=int(t) for t in times)):
            raise ValueError(tr("请在曲线编辑器调整这条自定义曲线。"))
    elif cmds.getAttr(attr)!=1.:
        raise ValueError(tr("请在曲线编辑器调整这条自定义曲线。"))
    if (type(onset) is not int or type(off) is not int or not info["start"]<=onset<off<=info["end"]
            or (len(times)==4 and onset<=times[1])):
        raise ValueError(tr("请检查弧长范围、段数和接力帧。"))
    title = "Pyrrha release "+uuid4().hex[:8]
    cmds.undoInfo(openChunk=True,chunkName=title)
    try:
        try:
            if times:
                cmds.cutKey(attr,time=(times[-2],times[-1]),clear=True)
            _key(node,[(onset,1.),(off,0.)])
            expected = times[:-2]+[onset,off]
            if (cmds.keyframe(attr,q=True,timeChange=True)!=expected
                    or cmds.keyframe(attr,q=True,valueChange=True)!=values[:-2]+[1.,0.]):
                raise RuntimeError(tr("强度关键帧写入失败。"))
        finally:
            cmds.undoInfo(closeChunk=True)
    except Exception:
        if cmds.undoInfo(q=True,undoName=True)==title:
            cmds.undo()
        raise
