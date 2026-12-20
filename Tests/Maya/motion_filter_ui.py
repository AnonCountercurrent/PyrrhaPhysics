"""Distinguish a frame mismatch from VP2 draw-state dependence with one fixed mesh."""
from hashlib import sha256
import json
import os
from pathlib import Path

from maya import cmds
from lighting import panel, material
from mapped_ui import opened, sample
from motion_view_ui import LIGHTS, transform
from redraw import stable
from sleeve_basis import checked, layout, require, sample as corners
from sleeve_preview import aim
from wrap import shape


def digest(obj):
    mesh = shape(obj)
    raw = corners(mesh)
    p = 1702*24
    n = 3280*36
    return {k:sha256(v).hexdigest() for k, v in zip(
        ("layout", "points", "normal", "tangent", "bitangent"),
        (layout(mesh), raw[:p], raw[p:p+n], raw[p+n:p+2*n], raw[p+2*n:]))}


def checks(root, log):
    from pyrrha_physics import map_material
    project, proof, ref, package = opened(root)
    mat = proof["material"]
    obj, active = mat["shape"], (mat["group"], mat["file"])
    visible = transform(obj)+".visibility"
    cmds.setAttr("Body.visibility", False)
    cmds.setAttr(mat["shader"]+".color", .8, .8, .8)
    view, cam, light = panel("FilterTrial", 90, (0, 116, 0))
    elbow = cmds.xform("Left_Elbow", query=True, translation=True, worldSpace=True)
    cameras = dict(elbow=(elbow, (-43, -32, 0), 64), front=((0, 116, 0), (-3, 6, 0), 204))
    specs = dict(elbow="grazing", front="front")
    out = project/"images"/root.name
    out.mkdir()
    attrs = ("enableTextureMaxRes", "textureMaxResolution", "textureAutoMaxResolution",
             "ssaoEnable", "motionBlurEnable", "multiSampleEnable", "consolidateWorld")
    info = dict(version=1, stem=os.environ["PYRRHA_GUI_DEMO"], receipt=os.environ["PYRRHA_GUI_RECEIPT"],
                motion=ref.id, stamp=ref.stamp, scene=proof["sceneSha256"], width=view.portWidth(),
                height=view.portHeight(), cameras=cameras, lights=LIGHTS, specs=specs,
                view=cmds.colorManagementPrefs(query=True, viewTransformName=True),
                settings={k:cmds.getAttr("hardwareRenderingGlobals."+k) for k in attrs
                          if cmds.objExists("hardwareRenderingGlobals."+k)}, files={}, tests={})
    yield 550

    def observe(name, network, path, mesh):
        sg, node = network
        require(cmds.ls(visible=True, type="mesh", long=True, noIntermediate=True) == [mesh]
                and cmds.sets(mesh, isMember=sg), "Unexpected shader or mesh "+name)
        params = {}
        if node:
            actual = map_material.resolved(node)
            require(actual and path.samefile(actual) and cmds.getAttr(node+".colorSpace") == "Raw",
                    "Unexpected image on "+node+" "+str(actual))
            params = {k:cmds.getAttr(node+"."+k) for k in (
                "filterType", "useFrameExtension", "frameExtension", "useHardwareTextureCycling")}
            params["input"] = Path(cmds.getAttr(node+".fileTextureName")).name
            params["resolved"] = path.name
        for camera, direction in specs.items():
            aim(cam, *cameras[camera])
            cmds.setAttr(light+".rotate", *LIGHTS[direction])
            yield 94
            yield from stable(view, out, info, name+"-"+camera, log)
        info["tests"][name] = dict(group=sg, params=params, geometry=digest(mesh), mesh=mesh,
                                   time=cmds.currentTime(q=True))

    plain = (material("ValueControl"), None)
    cmds.select(clear=True)
    for t in (55, 54, 98):
        key = "t%d-" % t
        if t != 55:
            cmds.currentTime(t)
        number = t-23
        path = ref.folder/("normal.%04d.png" % number)
        alternate = ref.folder/("normal.%04d.png" % (number-1))
        checked(path, package["frames"][number-1]["normal"]["sha256"])
        checked(alternate, package["frames"][number-2]["normal"]["sha256"])

        def load(name, image, extension=False, filt=3):
            tag = "Control%d%s" % (t, name)
            group = material(tag, image)
            node = tag+"RGB"
            cmds.setAttr(node+".filterType", filt)
            if extension:
                cmds.setAttr(node+".useFrameExtension", True)
                cmds.setAttr(node+".frameExtension", number)
            cmds.select(clear=True)
            return group, node

        def assigned(name, network, image=path, mesh=obj):
            cmds.sets(mesh, edit=True, forceElement=network[0])
            cmds.select(clear=True)
            yield from observe(key+name, network, image, mesh)

        def reshow(name, network):
            cmds.setAttr(visible, False)
            yield 105
            cmds.setAttr(visible, True)
            yield from observe(key+name, network, path, obj)

        yield from observe(key+"first", active, path, obj)
        yield from observe(key+"wait", active, path, obj)
        yield from reshow("reshow", active)
        cmds.currentTime(t-1)
        yield 155
        sample(proof, ref, package, t)
        yield from observe(key+"seek", active, path, obj)
        single = load("File", path)
        yield from assigned("single", single)
        yield from observe(key+"repeat", single, path, obj)
        yield from reshow("showFile", single)
        yield from assigned("neighbor", load("Prior", alternate), alternate)
        yield from assigned("reuse", single)
        yield from assigned("newFile", load("FileTwo", path))
        extension = load("Extension", ref.folder/"normal.0001.png", True)
        own = load("OwnBase", path, True)
        mip = load("Mip", path, filt=1)
        off = load("Off", path, filt=0)
        for name, pair in (("extension", extension), ("ownBase", own), ("mip", mip), ("off", off)):
            yield from assigned(name, pair)
        yield from assigned("plain", plain)
        yield from assigned("rebind", active)
        copy = cmds.duplicate(transform(obj), returnRootsOnly=True, name="FixedMesh#")[0]
        cmds.delete(copy, constructionHistory=True)
        other, = cmds.listRelatives(copy, shapes=True, noIntermediate=True, fullPath=True)
        cmds.setAttr(visible, False)
        cmds.setAttr(copy+".visibility", True)
        cmds.setAttr(other+".visibility", True)
        yield from assigned("fixedActive", active, mesh=other)
        yield from assigned("fixedFile", single, mesh=other)
        yield from assigned("fixedNew", load("FixedNew", path), mesh=other)
        for name, pair in (("fixedReturn", active), ("fixedExtension", extension),
                           ("fixedOwn", own), ("fixedMip", mip), ("fixedOff", off),
                           ("fixedRepeat", single)):
            yield from assigned(name, pair, mesh=other)
        # Switch only the number on one static file. Retain the geometry,
        # camera, shading group and numeric input of the image under test.
        yield from assigned("fixedBefore", extension, mesh=other)
        cmds.setAttr(extension[1]+".frameExtension", number-1)
        yield from observe(key+"fixedPrior", extension, alternate, other)
        cmds.setAttr(extension[1]+".frameExtension", number)
        yield from observe(key+"fixedAfter", extension, path, other)
        yield from assigned("fixedAgain", single, mesh=other)
        cmds.setAttr(copy+".visibility", False)
        cmds.setAttr(visible, True)
        yield from observe(key+"return", active, path, obj)
        log("Checked fixed pose "+str(t))
    cmds.setAttr(visible, False)
    yield 120
    yield from stable(view, out, info, "empty", log)
    checked(project/proof["scene"], proof["sceneSha256"])
    ref.check()
    raw = (json.dumps(info, indent=2, allow_nan=False)+"\n").encode()
    with (root/"measure.json").open("xb") as stream:
        stream.write(raw)
    log("Captured {} images {}".format(len(info["files"]), sha256(raw).hexdigest()))
