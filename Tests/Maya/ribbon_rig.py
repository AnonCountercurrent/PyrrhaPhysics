"""A continuous two-and-a-quarter turn strip, two trim bands, and a closed drum."""
import math
from bisect import bisect_right

from maya import cmds
from maya.api import OpenMaya as om
from fixture import only, output


def mesh(name, xyz, faces):
    fn = om.MFnMesh()
    fn.create(om.MPointArray(xyz), [len(f) for f in faces], [v for f in faces for v in f])
    obj = cmds.rename(om.MFnDagNode(fn.parent(0)).fullPathName(), name)
    cmds.sets(obj, edit=True, forceElement="initialShadingGroup")
    return obj, fn


def sample(turn, height, trim=0):
    r = 10.+.5*turn + trim
    angle = 2*math.pi*turn
    return (r*math.sin(angle),turn+3.6*(height-.5),r*math.cos(angle))


def quads(cols, rows, start=0):
    for i in range(cols):
        for j in range(rows):
            a = start+(rows+1)*i+j
            b = a+rows+1
            yield (a,b,b+1,a+1)


def split(cells):
    for a,b,c,d in cells:
        yield (a,b,c)
        yield (a,c,d)


def drum():
    xyz, cells, caps = [], [], []
    for i in range(64):
        angle = math.pi*i/32
        xyz.extend((9.5*math.sin(angle), 2.5*(j-4), 9.5*math.cos(angle)) for j in range(9))
        a,b = 9*i,9*((i+1)%64)
        cells.extend((a+j,b+j,b+j+1,a+j+1) for j in range(8))
        caps.extend([(576,b,a),(577,a+8,b+8)])
    xyz.extend([(0,-10,0),(0,10,0)])
    return mesh("Drum",xyz,list(split(cells))+caps)[0]


def decorate(name="RibbonDisplay"):
    coords, samples, faces, domains = [], [], [], []
    # Cross sections on the surface and slightly raised independent edge strips.
    for rows, lo, hi, h, v0, v1 in [(12,0.,1.,0.,.1,.9), (1,-.055,.012,.025,0.,.08),
                                    (1,.988,1.055,.025,.92,1.)]:
        start = len(faces)
        faces.extend(quads(288,rows,len(coords)))
        domains.append((start, len(faces)-1))
        for i in range(289):
            for j in range(rows+1):
                s = lo+(hi-lo)*j/rows
                coords.append(sample(i/128.,s,h))
                samples.append((i,s,v0+(v1-v0)*j/rows))
    obj, fn = mesh(name,coords,faces)
    for uv in ("map1","Weave","Turns"):
        if uv not in fn.getUVSetNames():
            fn.createUVSet(uv)
        keys, chart, assignment = {}, [], []
        for corners in faces:
            page = samples[corners[0]][0]//128 if uv=="Turns" else 0
            for vertex in corners:
                key = (page,vertex)
                if key not in keys:
                    i,_,v = samples[vertex]
                    u = {"map1":i/288., "Weave":i/24., "Turns":i/128.-page}[uv]
                    keys[key] = len(chart)
                    chart.append((u,v))
                assignment.append(keys[key])
        assert len(assignment) == 16128 and len(chart) == (4947 if uv=="Turns" else 4913)
        fn.setUVs([u for u,v in chart], [v for u,v in chart], uv)
        fn.assignUVs([4]*len(faces),assignment,uv)
    fn.setCurrentUVSetName("map1")
    for i in range(0, min(401,fn.numEdges), 13):
        fn.setEdgeSmoothing(i, False)
    fn.cleanupEdgeSmoothing()
    for i, (a,b) in enumerate(domains):
        key = "RibbonMat"+str(i)
        mat = cmds.shadingNode("lambert", asShader=True, name=key)
        color = ((.2,.47,.76),(.83,.4,.16),(.09,.62,.42))[i]
        cmds.setAttr(mat+".color",*color,type="double3")
        group = cmds.sets(empty=True,renderable=True,noSurfaceShader=True,name=key+"SG")
        cmds.connectAttr(mat+".outColor",group+".surfaceShader")
        cmds.sets("{}.f[{}:{}]".format(obj,a,b),edit=True,forceElement=group)
    return obj, [(i/288., h) for i,h,v in samples]


def layout(count, refine):
    """Add a midpoint per cell in a specified interval of the original strip."""
    if refine is None:
        return list(range(count+1))
    lo, hi = refine
    if not (type(lo) is type(hi) is int and 0 <= lo < hi <= count):
        raise ValueError("Invalid refinement interval")
    return sorted(list(range(count+1)) + [i+.5 for i in range(lo,hi)])


def material_coordinates(samples, stations, pad):
    # Map the original material chart into the simulation lattice. The
    # result's first coordinate indexes cells, before conversion to arc length.
    result = []
    n = len(stations)-1
    for t, v in samples:
        s = t*stations[-1]
        i = min(n-1,bisect_right(stations,s)-1)
        u = (s-stations[i])/(stations[i+1]-stations[i])
        result.append(((i+u)/n,(v+pad)/(1.+2*pad)))
    return result


def build(count=144, end=96, steps=4, display=True, physics=True, *, refine=None, cover_trim=False):
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="film")
    cmds.playbackOptions(minTime=0,maxTime=end,animationStartTime=0,animationEndTime=end)
    cmds.currentTime(0)
    body = drum()
    stations = layout(count, refine)
    pad = .055 if cover_trim else 0.
    xyz = [sample(2.25*i/count,(1.+2*pad)*j/6.-pad) for i in stations for j in range(7)]
    count = len(stations)-1
    source, fn = mesh("Ribbon",xyz,list(split(quads(count,6))))
    obj, samples = decorate() if display else (None,None)
    if display and (refine or cover_trim):
        samples = material_coordinates(samples, stations, pad)
    cmds.select(source)
    cloth = cmds.pyrCreateCloth()
    solver = only("pyrSolver")
    cmds.setAttr(solver+".substeps",steps)
    if physics:
        cmds.setAttr(cloth+".selfContact",True)
        cmds.setAttr(cloth+".thicknessMm",1.)
        cmds.select(source+".vtx[0:6]")
        assert cmds.pyrBindRest(cloth=cloth) == 7
        cmds.select(body)
        contact = cmds.pyrCreateCollider()
        cmds.setAttr(contact+".radiusMm",.5)
    assert sum(cmds.polyEvaluate(n,triangle=True) for n in cmds.ls(type="mesh",long=True,allPaths=True)) < 100000
    return dict(cloth=cloth, shape=output(), source=source, body=body, samples=samples, display=obj,
                solver=solver, count=count, rest=xyz, stations=stations)

def supports(r):
    """Material correspondence with nearest transverse edge and preserved trim offset."""
    n = r["count"]
    source = cmds.listRelatives(r["source"],shapes=True,fullPath=True)[0]
    indices = om.MFnMesh(om.MSelectionList().add(source).getDagPath(0)).getTriangles()[1]
    points=[]
    for t,h in r['samples']:
        u, v=t*n, min(6.,max(0.,h*6.))
        i,j=min(n-1,int(u)),min(5,int(v))
        x,y=u-i,v-j
        a=i*7+j
        face=2*(6*i+j)
        if x>=y:
            vertices=(a,a+7,a+8)
            vals=(1-x,x-y,y)
        else:
            vertices=(a,a+8,a+1)
            vals=(1-y,x,y-x)
            face+=1
        assert tuple(indices[3*face:3*face+3])==vertices
        points.append((face,)+vals)
    return points
