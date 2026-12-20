"""Measure real Maya 2022 Viewport 2.0 shading of calibrated normal maps."""
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import zlib

from maya import cmds, OpenMaya as om, OpenMayaUI as ui
from maya.api import OpenMaya as api

from wrap import shape


# Front, +/- tangent, +/- bitangent, oblique, negative Z and grazing.
DIRECTIONS = [(0., 0., 1.), (.6, 0., .8), (-.6, 0., .8), (0., .6, .8),
              (0., -.6, .8), (.48, .36, .8), (.6, 0., -.8), (.8, -.6, 0.)]
LIGHTS = {"front": (0, 0, 0), "east": (0, 48, 0), "west": (0, -48, 0),
          "north": (-48, 0, 0), "south": (48, 0, 0),
          "grazingE": (0, 72, 0), "grazingW": (0, -72, 0)}


def atlas(path, bits, inverted=False):
    """Two distinct rows of constant directions for orientation and channel tests."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))

    pixels = bytearray()
    block = 64
    width, height = block*len(DIRECTIONS), block*2
    for tiles in (DIRECTIONS, list(reversed(DIRECTIONS))):
        row = bytearray([0])
        for x, y, z in tiles:
            channels = (x, -y if inverted else y, z)
            codes = [int((v+1)*.5*((1 << bits)-1)+.5) for v in channels]
            row.extend(struct.pack(">3B" if bits == 8 else ">3H", *codes) * block)
        pixels.extend(row*block)
    with path.open("xb") as stream:
        stream.write(b"\x89PNG\r\n\x1a\n")
        stream.write(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bits, 2, 0, 0, 0)))
        stream.write(chunk(b"IDAT", zlib.compress(pixels)))
        stream.write(chunk(b"IEND", b""))


def panel(name, span, center=(0, 0, 0), angles=(0, 0, 0)):
    target = "modelPanel4"
    cam = cmds.camera(name=name, orthographic=True)[0]
    cmds.setAttr(cam+".rotate", *angles)
    direction = api.MVector(0, 0, max(200, span*3)).rotateBy(
        api.MEulerRotation(*(math.radians(x) for x in angles)))
    eye = api.MPoint(*center)+direction
    cmds.setAttr(cam+".translate", eye.x, eye.y, eye.z)
    cmds.modelPanel(target, edit=True, camera=cam)
    cmds.modelEditor(target, edit=True, rendererName="vp2Renderer", grid=False, headsUpDisplay=False,
                     selectionHiliteDisplay=False, displayAppearance="smoothShaded", displayTextures=True,
                     displayLights="all", manipulators=False, locators=False, joints=False, lights=False,
                     cameras=False, wireframeOnShaded=False, shadows=False, twoSidedLighting=False)
    cmds.displayPref(displayGradient=False)
    cmds.displayRGBColor("background", .04, .06, .08)
    cmds.setFocus(target)
    view = ui.M3dView()
    ui.M3dView.getM3dViewFromModelPanel(target, view)
    cmds.setAttr(cam+".orthographicWidth", span * view.portWidth()/view.portHeight())
    for key in ("ssaoEnable", "multiSampleEnable", "motionBlurEnable", "consolidateWorld"):
        if cmds.objExists("hardwareRenderingGlobals."+key):
            cmds.setAttr("hardwareRenderingGlobals."+key, 0)
    light = cmds.directionalLight(name=name+"Light", intensity=.95)
    parent = cmds.listRelatives(light, parent=True, fullPath=True)[0]
    cmds.select(clear=True)
    return view, cam, parent


def material(name, path=None, color_space="Raw", color=(.8, .8, .8)):
    shader = cmds.shadingNode("lambert", asShader=True, name=name)
    cmds.setAttr(shader+".diffuse", 1)
    cmds.setAttr(shader+".color", *color)
    group = cmds.sets(name=name+"SG", renderable=True, noSurfaceShader=True, empty=True)
    cmds.connectAttr(shader+".outColor", group+".surfaceShader")
    if path:
        file = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=name+"RGB")
        cmds.setAttr(file+".ignoreColorSpaceFileRules", True)
        cmds.setAttr(file+".fileTextureName", path.as_posix(), type="string")
        cmds.setAttr(file+".colorSpace", color_space, type="string")
        assert cmds.getAttr(file+".colorSpace") == color_space
        sampler = cmds.shadingNode("place2dTexture", asUtility=True)
        cmds.connectAttr(sampler+".outUV", file+".uvCoord")
        cmds.connectAttr(sampler+".outUvFilterSize", file+".uvFilterSize")
        bump = cmds.shadingNode("bump2d", asUtility=True, name=name+"Tangent")
        cmds.setAttr(bump+".bumpInterp", 1)
        cmds.setAttr(bump+".bumpDepth", 1.)
        cmds.connectAttr(file+".outAlpha", bump+".bumpValue")
        cmds.connectAttr(bump+".outNormal", shader+".normalCamera")
    return group


def capture(view, path):
    cmds.refresh(force=True)
    image = om.MImage()
    view.readColorBuffer(image, True)
    image.writeToFile(path.as_posix(), "png")
    return sha256(path.read_bytes()).hexdigest()


def patch(x, y, u, v, mirrored, group, normal):
    points = [(x+dx*.42, y+dy*.42, 0.) for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    fn = api.MFnMesh()
    counts, ids = [3, 3], [0, 1, 2, 2, 3, 0]
    fn.create([api.MPoint(*p) for p in points], counts, ids)
    du = (-1 if mirrored == "U" else 1)*.35/len(DIRECTIONS)
    dv = (-1 if mirrored == "V" else 1)*.18
    fn.setUVs([u-du, u+du, u+du, u-du], [v-dv, v-dv, v+dv, v+dv])
    fn.assignUVs(counts, ids)
    if normal:
        fn.setVertexNormals([api.MVector(*normal)]*4, [0, 1, 2, 3])
    fn.updateSurface()
    mesh = fn.fullPathName()
    cmds.sets(mesh, edit=True, forceElement=group)
    fn = shape(mesh)
    return [list(fn.getFaceVertexNormal(0, 0, api.MSpace.kWorld)),
            list(fn.getFaceVertexTangent(0, 0, api.MSpace.kWorld)),
            list(fn.getFaceVertexBinormal(0, 0, api.MSpace.kWorld))]

def checks(root, log):
    cmds.file(new=True, force=True)
    data = root / "calibration"
    data.mkdir()
    raw = data / "raw16.png"
    small = data / "raw8.png"
    inverted = data / "negativeG.png"
    atlas(raw, 16)
    atlas(small, 8)
    atlas(inverted, 16, True)
    setups = [("reference", None), ("raw16", raw), ("raw8", small), ("bottom", raw),
              ("green", inverted), ("mirrorU", raw), ("mirrorV", raw), ("sRGB", raw)]
    report = dict(directions=DIRECTIONS, rows={}, lights=LIGHTS, files={})
    for j, (key, path) in enumerate(setups):
        group = material("Patch_"+key, path, "sRGB" if key == "sRGB" else "Raw")
        row = []
        for i, normal in enumerate(DIRECTIONS):
            x = i - (len(DIRECTIONS)-1)*.5
            y = (len(setups)-1)*.5-j
            u = (i+.5)/len(DIRECTIONS)
            v = .25 if key == "bottom" else .75
            mirror = key[-1] if key.startswith("mirror") else ""
            axes = patch(x, y, u, v, mirror, group, normal if not path else None)
            row.append(dict(center=[x, y], axes=axes))
        report["rows"][key] = row
    view, cam, light = panel("Calibration", 8.5)
    yield 850
    w, h = view.portWidth(), view.portHeight()
    report.update(width=w, height=h, unitsPerPixel=cmds.getAttr(cam+".orthographicWidth")/w,
                  renderer=cmds.modelEditor("modelPanel4", query=True, rendererName=True),
                  colorManagement=cmds.colorManagementPrefs(query=True, cmEnabled=True),
                  view=cmds.colorManagementPrefs(query=True, viewTransformName=True))
    log("Calibration {} x {}, {}".format(w, h, report["view"]))
    for name, angles in LIGHTS.items():
        cmds.setAttr(light+".rotate", *angles)
        yield 230
        report["files"][name] = capture(view, data / (name+".png"))
    (data / "measure.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    log("Calibration views captured")
