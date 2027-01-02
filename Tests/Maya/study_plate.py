"""Small Maya swatch with a prescribed support path, all dimensions in metres."""
import json
import math
import os
from pathlib import Path
import sys

from maya import cmds, standalone
from maya.api import OpenMaya as om

from constraints import key
from fixture import maya_directory, only, output
from single_run import capture, mount


def surface(name, vertices, triangles):
    points = om.MPointArray([tuple(100*v for v in p) for p in vertices])
    node = om.MFnMesh().create(points, [3]*(len(triangles)//3), triangles)
    transform = cmds.rename(om.MFnDagNode(node).fullPathName(), name)
    cmds.sets(transform, e=True, forceElement="initialShadingGroup")
    return transform


def build(root, variant):
    if (root.parent/(variant+".json")).exists() or (root/"scenes"/(variant+".mb")).exists():
        raise FileExistsError("Use a fresh project for "+variant)
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    length = 124
    cmds.playbackOptions(min=0, max=length, ast=0, aet=length)
    cmds.currentTime(0)
    slope = 0. if variant in ('spin', 'tilt', 'stretch') else .175
    c = 1/math.hypot(1., slope)
    s = slope*c

    def point(u, z, h=0.):
        return c*u-s*h, s*u+c*h, z

    grid, ids = [], []
    for j in range(7):
        for i in range(7):
            grid.append(point((i-3)*.005, (j-3)*.005, .00149))
            if i and j:
                a = j*7+i
                ids.extend([a-8, a-1, a-7, a, a-7, a-1])
    swatch = surface("Swatch", grid, ids)
    if variant in ("edge", "bridge", "winding", "reorder", "micro", "hinge"):
        z = 0. if variant == "edge" else .00215
        if variant == "micro":
            z = .000041
        body = [point(-.1, z-.1), point(-.1, z+.1), point(.1, z+.1), point(.1, z-.1)]
        if variant == "hinge":
            body[1] = point(-.1, z+.1, -.0015)
        triangles = [0, 1, 2, 0, 2, 3]
        if variant == "winding":
            triangles = [0, 2, 1, 0, 3, 2]
        if variant == "reorder":
            triangles = [0, 2, 3, 0, 1, 2]
        plate = surface("Support", body, triangles)
    elif variant == "paired":
        both = [point(x, z, h) for h in (0., .00298) for x,z in ((-.14,-.1),(0.,.14),(.14,-.1))]
        plate = surface("Support", both, [0,1,2,3,5,4])
    else:
        plate = surface("Support", [point(-.14, -.1), point(0., .14), point(.14, -.1)], [0, 1, 2])
    # A launch in the tangent direction, return along the same line, then hold.
    # Only the final four frames move in the normal direction.
    path = [(0, 0), (120, 0)]
    if variant == "reverse":
        path = [(0, 0), (30, 0), (38, .012), (46, 0), (120, 0)]
    elif variant == "edge":
        path = [(0, 0), (30, 0), (31, .018), (120, .018)]
    elif variant in ("winding", "bridge", "reorder", "hinge"):
        path = [(0, 0), (30, 0), (32, .014), (56, .014), (58, 0), (120, 0)]
    elif variant == "spin":
        key(plate+".rotateY", [(0, 0), (30, 0), (64, 100), (84, 150), (120, 150)])
    elif variant == "tilt":
        key(plate+".rotateZ", [(0, 0), (30, 0), (60, -12), (90, 12), (120, 0)])
    elif variant == "stretch":
        key(plate+".scaleX", [(0, 1), (30, 1), (58, 1.04), (89, .98), (120, 1)])
        key(plate+".scaleZ", [(0, 1), (30, 1), (58, .99), (89, 1.02), (120, 1)])
    elif variant == "pins":
        path = [(0, 0), (30, 0), (52, .01), (71, -.008), (87, 0), (120, 0)]
    elif variant not in ("withdraw", "micro", "recontact", "paired"):
        raise ValueError("Unknown single-plate variant")
    for axis, index in (("X", 0), ("Y", 1)):
        values = [(t, 100*point(u, 0.)[index]) for t, u in path]
        if variant == "recontact":
            values = [(t,100*point(0.,0.,h)[index]) for t,h in
                      ((0,0.),(60,0.),(61,-.02),(120,-.02),(124,-.27))]
        elif variant != "paired":
            values.append((length, 100*point(path[-1][1], 0., -.25)[index]))
        key(plate+".translate"+axis, values)
    cmds.currentTime(0)
    cmds.select(swatch)
    cloth = cmds.pyrCreateCloth()
    cmds.setAttr(cloth+".thicknessMm", 1.)
    cmds.setAttr(cloth+".selfContact", True)
    if variant == "pins":
        cmds.select(output()+".vtx[6]", output()+".vtx[48]", replace=True)
        assert cmds.pyrBindRest() == 2
    else:
        assert cmds.pyrBindRest(cloth=cloth, noFixed=True) == 0
    solver = only("pyrSolver")
    cmds.setAttr(solver+".substeps", 8)
    cmds.setAttr(solver+".strictConvergence", True)
    if variant == "pins":
        cmds.setAttr(solver+".extendNewtonLimit", True)
    cmds.select(plate)
    collider = cmds.pyrCreateCollider()
    cmds.setAttr(collider+".radiusMm", .5)
    cmds.setAttr(collider+".friction", .35)
    if variant != "pins":
        cmds.setAttr(cloth+".initialization", 1)
    dest, result = capture(cloth)
    mount(dest, cloth)
    cmds.select(output())
    cmds.viewFit("persp")
    cmds.file(rename=(root/"scenes"/(variant+".mb")).as_posix())
    cmds.file(save=True, type="mayaBinary", force=True)
    with (root.parent/(variant+".json")).open("x") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    standalone.initialize(name="python")
    try:
        import pyrrha_physics as pp
        pp.load_plugin()
        project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        maya_directory(project)
        for case in sys.argv[1:]:
            build(project, case)
    finally:
        standalone.uninitialize()
