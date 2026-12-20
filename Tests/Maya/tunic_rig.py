"""Two separately skinned, open sleeveless garments for the moving-body shot."""
from maya import cmds

from garments import shape
from hem_demo import stage_camera
from hem_rig import animate, bind_grab, build, shade, shell, skin

# The lining extends below the overshirt. A lower shoulder also leaves
# clearance at the nearly horizontal faces around the neck (cm).
LINER = (
    (79, 19.85, 13.45), (88, 19.45, 13.25), (94, 18.70, 12.55),
    (103, 17.65, 12.25), (111, 17.60, 12.40), (122, 18.5, 13.05),
    (131, 19.90, 13.65), (137.7, 20.65, 13.1), (141.3, 20.8, 11.70),
    (143.6, 19.6, 10.45), (145.15, 16.4, 9.15), (146.2, 12.65, 8.20),
    (147.4, 7.95, 7.20)
)


def uid(node):
    value, = cmds.ls(node, uuid=True)
    return value


def inner(segments):
    from pyrrha_physics import scene
    count = 40
    shirt, points, mesh, ids = shell("Liner", LINER, count, 3.3, True, segments)
    shade(shirt, "LinerGold", (.88, .38, .07))
    skin(shirt, points, ["Pelvis", "Spine"], mesh)
    cmds.select(shirt)
    cloth = cmds.rename(cmds.pyrCreateCloth(), "Liner_Cloth")
    cmds.rename(scene.material_for(cloth), "Liner_Physics")
    assert cmds.pyrBindRest(noFixed=True, cloth=cloth) == 0
    output = shape(scene.cache_for(cloth))
    top = max(j for j, _ in ids)
    follow = mesh.scalars([float(j >= top-1) for j, _ in ids])
    collar = [v for v,w in enumerate(follow) if w>0]
    for value in sorted(set(follow)-{0}):
        cmds.select([output+".vtx[{}]".format(v) for v in collar if follow[v]==value])
        cmds.pyrSetWeights(node=cloth, selectedVertices=True, value=value)
    assert all(abs(a-b)<1e-6 for a,b in zip(cmds.getAttr(cloth+".followWeights"), follow))
    cmds.setAttr(cloth+".followStrength", 1)
    hem = [ids[j, count//2+3] for j in (0,1)]
    return dict(shirt=shirt, cloth=cloth, shape=output, points=points, faces=mesh.faces,
                collar=collar, hem=hem)


def fixture(segments=1, substeps=6, end=120, still=False):
    from pyrrha_physics import layer_capture, scene
    outer = build(palm_collision=False, substeps=substeps, segments=segments, end=end)
    if still:
        for plug in ("Pelvis.translateX", "Spine.rotateZ", "Spine.rotateY"):
            cmds.cutKey(plug, clear=True)
            cmds.setAttr(plug, 0)
    cmds.setAttr(outer["solver"] + ".femPreconditioner", 1)
    liner = inner(segments)
    stage_camera()
    cmds.setAttr("persp.translate", 86, 119, 247)
    cmds.setAttr("persp.rotate", -1.4, 19., 0.)
    cmds.setAttr("perspShape.centerOfInterest", 262.)
    cmds.setAttr("Palm.visibility", False)
    cmds.currentTime(0)
    scene.choose(outer["cloth"])
    cmds.select(clear=True)
    garments = (outer, liner)
    check = layer_capture.inspect(*(g["cloth"] for g in garments))
    assert check["clear"], check
    for g,m in zip(garments, check["members"]):
        assert m["vertices"] == len(g["points"]) and m["triangles"] == len(g["faces"])
        assert m["clothId"] == uid(g["cloth"]) and m["start"] == 0 and m["end"] == end
        g["cache"] = scene.cache_for(g["cloth"])
    return garments, check


def grip(outer):
    cmds.currentTime(20)
    assert cmds.getAttr(outer["cache"]+".outStatus") == "cache"
    left = bind_grab(outer, "Left", outer["hem"], 6.5)
    animate(left, "strength", [(0,0), (20,0), (25,1), (60,1), (80,1), (85,0), (120,0)], True)
    cmds.select(clear=True)
    return uid(left)
