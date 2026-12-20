"""Actual VP2 shading on a verified hem pose, in an isolated test session."""
from array import array
from hashlib import sha256
import json
import math
import os
import subprocess

from maya import cmds
from maya.api import OpenMaya as om

from fixture import only, output
from lighting import panel, material, capture
from wrap import shape, wrapped


def read(path):
    return json.loads(path.read_bytes())


def checked(project, key, frame, kind="wrapOutput"):
    from pyrrha_physics import worker_path

    folder = project / "data" / "pyrrha" / "bakes" / key
    meta = folder/"snapshot.json"
    batch = folder/"textures"/"batch.json"
    args = [str(worker_path().with_name("PyrrhaBakeWorker.exe")), "verify", "--input", str(meta),
            "--expect", meta.with_suffix(".sha256").read_text().strip(),
            "--batch", batch.with_suffix(".sha256").read_text().strip()]
    response = json.loads(subprocess.check_output(args, timeout=90).splitlines()[-1])
    doc = read(meta)
    assert response["phase"] == "complete" and response["report"] == read(batch)["report"]
    assert doc["receiver"]["kind"] == kind and frame in doc["frames"]
    assert doc["texture"]["bits"] == 16 and not doc["texture"]["invertGreen"]
    image = batch.parent / ("frame-{}".format(frame)) / "normal.png"
    return folder, doc, image, response["batchSha256"]


def attributes(folder, doc, frame, hi, lo):
    uv = doc["receiver"]["uvSet"]
    details = []
    layout = folder/"layout.bin"
    with layout.open("rb") as stream:
        def block(n, kind):
            data = array(kind)
            data.fromfile(stream, n)
            return data
        for key, fn in (("source", hi), ("receiver", lo)):
            size = doc[key]["vertices"]
            count = doc[key]["triangles"]
            bind = block(size*3, "f")
            ids = block(count*3, "I")
            assert fn.numVertices == size and fn.numPolygons == count
            assert ids == array("I", fn.getVertices()[1])
            details.append((bind, ids))
        assigned = block(doc["receiver"]["triangles"]*3, "I")
        assert assigned == array("I", lo.getAssignedUVs(uv)[1])
        coords = block(doc["receiver"]["uvCount"]*2, "f")
        assert coords == array("f", (s for pair in zip(*lo.getUVs(uv)) for s in pair))
        assert not stream.read()
    assert lo.currentUVSetName() == uv
    with (folder/"poses.bin").open("rb") as stream:
        stream.seek(doc["frames"].index(frame)*doc["sampleBytes"])
        assert block(1, "i")[0] == frame
        for fn in (hi, lo):
            world = om.MSpace.kWorld
            xyz = block(fn.numVertices*3, "d")
            assert xyz == array("d", (p[k]*.01 for p in fn.getPoints(world) for k in range(3)))
            n = fn.getNormals(world)
            axes = [[n[i] for i in fn.getNormalIds()[1]]]
            if fn == lo:
                axes.extend([fn.getTangents(world, uv), fn.getBinormals(world, uv)])
            for axis in axes:
                values = block(len(axis)*3, "f")
                delta = max(abs(p[k]-values[i*3+k]) for i, p in enumerate(axis) for k in range(3))
                assert delta < 1e-5, delta
    return details

def reference(mapping, details, hi, lo):
    """Keep the low shape and transfer the high corner normals using generator data."""
    (bound, ids), (rest, faces) = details
    n = mapping["segments"]
    low = lo.getPoints(om.MSpace.kWorld)
    pts = []
    worst = 0.
    weights = mapping["parent"]
    assert len(weights) == hi.numVertices
    for vertex, (face, a, b, c) in enumerate(weights):
        assert a+b+c == n
        address = [(w/n, faces[3*face+j]) for j, w in enumerate((a, b, c))]
        for k in range(3):
            p = sum(s*rest[3*v+k] for s, v in address)
            worst = max(worst, abs(p-bound[3*vertex+k]))
        pts.append(om.MPoint(*(sum(s*low[v][k] for s, v in address) for k in range(3))))
    assert worst < 5e-7, worst
    # The independent image comparison never depends on the generated PNG here.
    source = hi.getNormals(om.MSpace.kWorld)
    normals = [om.MVector(*source[j]) for j in hi.getNormalIds()[1]]
    fn = om.MFnMesh()
    fn.create(pts, [3]*hi.numPolygons, list(ids))
    fn.setFaceVertexNormals(normals, [i//3 for i in range(len(ids))], list(ids))
    fn.updateSurface()
    mesh = fn.fullPathName()
    fn = shape(mesh)
    observed = fn.getNormals(om.MSpace.kWorld)
    delta = max((om.MVector(*observed[j])-normals[i]).length()
                for i, j in enumerate(fn.getNormalIds()[1]))
    assert delta < 2e-6, delta
    return mesh, dict(maxBindComponentMm=worst*1000, referenceAxisError=delta)


def compare_group(high, low, ref, image):
    plain = material("ViewGrey")
    mapped = material("ViewDetail", image)
    wrong = material("ViewGamma", image, "sRGB")
    paths = [high, low, ref]
    for obj in cmds.ls(type="mesh", long=True, noIntermediate=True):
        if obj not in paths:
            cmds.setAttr(obj+".visibility", False)
    for mesh in paths:
        cmds.sets(mesh, edit=True, forceElement=plain)
    modes = {"high": (high, plain), "plain": (low, plain), "reference": (ref, plain),
             "mapped": (low, mapped), "gamma": (low, wrong)}
    return paths, modes


def set_mode(paths, obj, material_group):
    for path in paths:
        cmds.setAttr(path+".visibility", path == obj)
    cmds.sets(obj, edit=True, forceElement=material_group)
    cmds.select(clear=True)


def trio(paths, image, light, azimuth):
    high, low, ref = paths
    cmds.setAttr(ref+".visibility", False)
    for name in (low, high):
        cmds.setAttr(name+".visibility", True)
    standard = material("Blue", color=(.048, .234, .31))
    mapped = material("BlueWrinkles", image, color=(.048, .234, .31))
    transform = cmds.listRelatives(low, parent=True, fullPath=True)[0]
    left = cmds.duplicate(cmds.listRelatives(high, parent=True, fullPath=True)[0],
                          name="HighReference", returnRootsOnly=True)[0]
    right = cmds.duplicate(transform, name="MappedDisplay", returnRootsOnly=True)[0]
    cmds.setAttr(high+".visibility", False)
    for name, sign, group in ((left, -1, standard), (right, 1, mapped)):
        angle = math.radians(azimuth)
        # Skinning may have locked translation on the copied garment.
        holder = cmds.createNode("transform", name="ComparisonOffset")
        name = cmds.parent(name, holder, relative=True)[0]
        dx, dz = sign*52*math.cos(angle), -sign*52*math.sin(angle)
        cmds.setAttr(holder+".translate", dx, 0, dz)
        dst = cmds.listRelatives(name, shapes=True, noIntermediate=True, fullPath=True)[0]
        src_points = shape(high if sign < 0 else low).getPoints(om.MSpace.kWorld)
        placed = shape(dst).getPoints(om.MSpace.kWorld)
        assert len(placed) == len(src_points) and cmds.getAttr(dst+".visibility")
        assert max((b-a-om.MVector(dx, 0, dz)).length() for a, b in zip(src_points, placed)) < 1e-5
        cmds.sets(name, edit=True, forceElement=group)
    cmds.sets(low, edit=True, forceElement=standard)
    cmds.setAttr(light+".rotate", -23, -37, 0)
    cmds.setAttr(light+".intensity", 1.12)
    fill = cmds.directionalLight(name="SoftFill", intensity=.47)
    cmds.setAttr(cmds.listRelatives(fill, parent=True)[0]+".rotate", 12, 70, 0)
    rim = cmds.directionalLight(name="Rim", intensity=.69)
    cmds.setAttr(cmds.listRelatives(rim, parent=True)[0]+".rotate", -32, 174, 0)
    cmds.ambientLight(intensity=.13, ambientShade=0.)
    cmds.modelEditor("modelPanel4", edit=True, twoSidedLighting=True)
    cmds.setAttr("hardwareRenderingGlobals.multiSampleEnable", 1)
    cmds.setAttr("hardwareRenderingGlobals.multiSampleCount", 4)
    cmds.setAttr("hardwareRenderingGlobals.ssaoEnable", 1)
    cmds.setAttr("hardwareRenderingGlobals.ssaoRadius", 2.)
    cmds.setAttr("hardwareRenderingGlobals.ssaoAmount", 1.2)
    cmds.displayRGBColor("background", .13, .155, .18)
    cmds.select(clear=True)

def checks(root, log):
    project = root.parents[1]
    key = os.environ["PYRRHA_GUI_SNAPSHOT"]
    sample = os.environ["PYRRHA_GUI_DEMO"]
    frame = int(os.environ.get("PYRRHA_GUI_FRAME", 60))
    folder, doc, image, batch = checked(project, key, frame)
    saved = sha256(image.read_bytes()).hexdigest()
    info = read(project/"data"/sample/"contact.json")
    wrap = read(project/"data"/info["source"]/"wrap.json")
    demo = project/"data"/wrap["demo"]
    mapping = read(demo/"mapping.json")
    path = project/info["scene"]
    prior = sha256(path.read_bytes()).hexdigest()
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(path.as_posix(), open=True, force=True)
    cmds.currentTime(frame)
    node, cache = only("pyrWrap"), only("pyrCache")
    assert cmds.getAttr(cache+".outStatus") == "cache"
    assert cmds.getAttr(node+".outContact") in ("clear", "adjusted")
    assert cmds.getAttr(node+".bindingHash") == doc["receiver"]["bindingHash"]
    assert cmds.ls(node, uuid=True)[0] == doc["receiver"]["wrapId"]
    assert cmds.ls(cache, uuid=True)[0] == doc["source"]["cacheId"]
    assert read(project/cmds.getAttr(cache+".manifestPath"))["outputHash"] == doc["source"]["outputHash"]
    high, low = [cmds.ls(m, long=True)[0] for m in (output(), wrapped(node))]
    assert cmds.ls(high, uuid=True)[0] == doc["source"]["shapeId"]
    assert cmds.ls(low, uuid=True)[0] == doc["receiver"]["shapeId"]
    hi, lo = shape(high), shape(low)
    details = attributes(folder, doc, frame, hi, lo)
    ref, error = reference(mapping, details, hi, lo)
    log("Material reference " + str(error))
    paths, modes = compare_group(high, low, ref, image)
    azimuth = 17
    view, cam, light = panel("ClothComparison", 79, (0, 114.5, 0), (-3, azimuth, 0))
    yield 800
    data = root / "shading"
    data.mkdir()
    tests = {"left": (-22, -36, 0), "right": (8, 67, 0), "front": (-4, 18, 0)}
    report = dict(snapshot=key, demo=sample, frame=frame, batch=batch, reference=error,
                  view=cmds.colorManagementPrefs(query=True, viewTransformName=True),
                  lights=tests, width=view.portWidth(), height=view.portHeight(), files={})
    for name, (obj, group) in modes.items():
        set_mode(paths, obj, group)
        yield 420
        for direction, rotation in tests.items():
            cmds.setAttr(light+".rotate", *rotation)
            yield 130
            filename = direction+"-"+name+".png"
            report["files"][filename] = capture(view, data/filename)
        log("Captured " + name)
    trio(paths, image, light, azimuth)
    yield 950
    output_path = project/"images"/root.name
    output_path.mkdir(parents=True)
    capture(view, output_path/"trio.png")
    from hem_preview import render
    render(view, output_path/"comparison.png", 800)
    # A close view under the same lights. Translate the camera with each mesh.
    eye = om.MPoint(8, 99, 14)+om.MVector(0, 0, 200).rotateBy(
        om.MEulerRotation(math.radians(-3), math.radians(azimuth), 0))
    cmds.setAttr(cam+".orthographicWidth", 44)
    for sign, name in ((-1, "high"), (0, "plain"), (1, "mapped")):
        offset = om.MVector(52, 0, 0).rotateBy(om.MEulerRotation(0, math.radians(azimuth), 0))
        pos = eye + offset*sign
        cmds.setAttr(cam+".translate", pos.x, pos.y, pos.z)
        yield 230
        render(view, output_path/("hem-"+name+".png"), 680)
    assert sha256(path.read_bytes()).hexdigest() == prior
    assert sha256(image.read_bytes()).hexdigest() == saved
    (data/"measure.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    log("Completed " + str(output_path))
