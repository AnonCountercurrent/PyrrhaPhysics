"""Two 7x7 swatches share one moving triangle, including their local point IDs.

Run in mayapy with an empty PYRRHA_TEST_PROJECT. A half turn of the table
would drive the two centres in opposite directions. Shorter reversals keep
both swatches inside the same face, even with a frictionless contact.
"""
import json
import os
from pathlib import Path
import sys

from maya import cmds, standalone

from fixture import maya_directory, only
from slot_rig import solve, uid
from study_plate import key, surface


def panel(name, z):
    vertices, faces = [], []
    for j in range(7):
        for i in range(7):
            vertices.append(((i-3)*.005, .00149, z+(j-3)*.005))
            if i and j:
                a = j*7+i
                faces.extend([a-8, a-1, a-7, a, a-7, a-1])
    return surface(name, vertices, faces)


def build(project, case):
    from pyrrha_physics import solver_options as options

    if case not in ("both", "repeat", "swap", "zero", "zero-swap", "clear"):
        raise ValueError(case)
    record = project.parent/(case+".json")
    scene = project/"scenes"/(case+".mb")
    if record.exists() or scene.exists():
        raise FileExistsError("Use a fresh project")
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(min=0, max=42, ast=0, aet=42)
    cmds.currentTime(0)
    table = surface("Table", [(-.23, 0., -.15), (0., 0., .27), (.23, 0., -.15)], [0, 1, 2])
    key("Table.rotateY", [(0, 0), (6, 0), (14, 27), (22, 27), (30, 0), (38, 0), (42, 0)])
    key("Table.translateY", [(0, 0), (38, 0), (42, -25)])
    cmds.currentTime(0)
    nodes = []
    for i, (name, z) in enumerate((("South", -.04), ("North", .04))):
        obj = panel(name, z)
        cmds.select(obj)
        cloth = cmds.pyrCreateCloth()
        block = int(bool(i) != case.endswith("swap"))
        cmds.rename(cloth, "abc10000-0000-0000-0000-00000000000"+str(1+block), uuid=True)
        cmds.setAttr(cloth+".thicknessMm", 1.)
        cmds.setAttr(cloth+".selfContact", True)
        assert cmds.pyrBindRest(cloth=cloth, noFixed=True) == 0
        # A rest-start Maya job needs a binding. Verify zero active Follow
        # strength in the recorded stream before using a run as free motion.
        cmds.pyrSetWeights(node=cloth, allVertices=True, value=1.)
        cmds.setAttr(cloth+".followStrength", 0.)
        nodes.append(cloth)
    solver = only("pyrSolver")
    cmds.setAttr(solver+".substeps", 8)
    cmds.setAttr(solver+".strictConvergence", True)
    cmds.setAttr(solver+".extendNewtonLimit", True)
    cmds.select(table)
    support = cmds.pyrCreateCollider()
    cmds.rename(support, "abc10000-0000-0000-0000-000000000003", uuid=True)
    cmds.setAttr(support+".radiusMm", .5)
    cmds.setAttr(support+".friction", .35)
    if case.startswith("zero") or case == "clear":
        options.set_friction(nodes[1], support, 0.)
        if case == "clear":
            options.set_friction(nodes[1], support, None)
            assert not options.find(nodes[1], support)
    take = solve(nodes[::-1] if case in ("repeat", "zero-swap") else nodes)
    group = take.directory
    mapping = take.result.mapping
    members = {r["clothId"]: r for r in mapping["members"]}
    stats = dict(group=group.name, ids=[uid(n) for n in nodes],
                 bases=[members[uid(n)]["vertexBase"] for n in nodes],
                 minimum=mapping["stepMinimum"]["distance"], inputHash=mapping["combinedInputHash"])
    assert stats["bases"] == ([49, 0] if case.endswith("swap") else [0, 49])
    assert stats["minimum"] >= mapping["thickness"]-1.e-6
    cmds.pyrAttachLayers("cache/pyrrha/%s/result.json" % take.jobs[0])
    cmds.currentTime(14)
    cmds.select("North", "South")
    cmds.viewFit("persp")
    cmds.currentTime(0)
    cmds.file(rename=scene.as_posix())
    cmds.file(save=True, type="mayaBinary", force=True)
    with record.open("x") as f:
        json.dump(stats, f, allow_nan=False, indent=2)
    print(case, stats, flush=True)


if __name__ == "__main__":
    standalone.initialize(name="python")
    try:
        import pyrrha_physics as pp
        pp.load_plugin()
        project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        maya_directory(project)
        for variant in sys.argv[1:]:
            build(project, variant)
    finally:
        standalone.uninitialize()
