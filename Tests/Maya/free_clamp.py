"""Generate independent free-grip trials on a pair of vertical moving plates."""
import json
import os
from pathlib import Path
import struct
import sys
from maya import cmds as c, standalone
from maya.api import OpenMaya as om
from fixture import maya_directory, only, output
from constraints import key
from single_run import capture, mount


def grid(name, cols, rows, step, x, y, z):
    points, corners = [], []
    for j in range(rows):
        for i in range(cols):
            points.append(((step*(i-cols//2)+x)*.1, (step*(j-rows//2)+y)*.1, z*.1))
            if i and j:
                a = j*cols+i
                b = a-cols-1
                corners.extend([b,a-1,b+1,a,b+1,a-1])
    return mesh(name, points, corners)


def support(name, case):
    if case not in ("wide", "diagonal"):
        return grid(name, 9, 7, 25, 1.7, 2.1, 0)
    # Same rectangular outline, same five samples, surface normal and area.
    # Flip one interior edge so it either crosses or avoids the swatch.
    uv = [(-100,-75), (-100,75), (0,75), (100,75), (100,-75)]
    points = [((x+1.7)*.1, (y+2.1)*.1, 0.) for x,y in uv]
    tris = [0,1,2, 0,2,4, 2,3,4] if case == "wide" else [0,1,2, 0,2,3, 0,3,4]
    return mesh(name, points, tris)


def mesh(name, points, corners):
    obj = om.MFnMesh().create(om.MPointArray(points), [3]*(len(corners)//3), corners)
    transform = c.rename(om.MFnDagNode(obj).fullPathName(), name)
    c.sets(transform, e=True, forceElement="initialShadingGroup")
    return transform


def setup(gap, case, sub=8):
    c.file(new=True,force=True)
    c.currentUnit(linear="cm",time="ntsc")
    c.playbackOptions(min=0,max=139,ast=0,aet=139)
    c.currentTime(0)
    patch = grid("Swatch",7,7,5,0,0,0)
    hand = c.spaceLocator(name="Clamp")[0]
    lift = 0 if case == "still" else 2
    key(hand+".ty", [(0,0),(15,0),(30,lift),(139,lift)])
    pads = []
    for s in ([1] if case == "one" else [1,-1]):
        pad = support("Front" if s>0 else "Rear", case)
        c.parent(pad, hand, relative=True)
        hold = (1+gap)*.1
        key(pad+".tz",[(0,s*.149),(2,s*hold),(120,s*hold),(124,s*2.65),(139,s*2.65)])
        pads.append(pad)
    c.currentTime(0)
    c.select(patch)
    cloth = c.pyrCreateCloth()
    c.setAttr(cloth+".thicknessMm",1.)
    c.setAttr(cloth+".selfContact",True)
    assert c.pyrBindRest(cloth=cloth,noFixed=True) == 0
    solver = only("pyrSolver")
    c.setAttr(solver+".substeps",sub)
    c.setAttr(solver+".strictConvergence",True)
    for pad in pads:
        c.select(pad)
        shape = c.pyrCreateCollider()
        c.setAttr(shape+".radiusMm",.5)
        c.setAttr(shape+".friction",0 if case=="zero" else .35)
    if case != "driven":
        c.setAttr(cloth+".initialization",1)
        return cloth, None
    c.currentTime(15)
    c.select([output()+".vtx[{}]".format(7*j+i) for j in range(2,5) for i in range(2,5)])
    grab = c.pyrCreateConstraint(kind="grab",cloth=cloth)
    c.pyrPickTarget(constraint=grab,target=hand)
    c.setAttr(grab+".muteStrength",True)
    c.currentTime(0)
    return cloth, grab


def solve(root, cloth, tag, gap, save=True):
    dest = root.parent/(tag+".json")
    if dest.exists():
        raise FileExistsError(str(dest))
    path, rec = capture(cloth, strict=False)
    row = dict(tag=tag, gap=gap, job=path.name, code=rec["code"], workerSeconds=rec["workerSeconds"])
    if not rec["code"]:
        mount(path,cloth)
        q = (path/"output/positions.bin").read_bytes()
        assert len(q)==140*49*12
        def mean(frame):
            p = struct.unpack_from("<147f",q,frame*49*12)
            return sum(p[1::3])*1000/49
        row["heights"] = [mean(f) for f in (0,2,15,30,60,120,124,139)]
        row["holdMmS"] = (mean(60)-mean(120))*.5
        row["releaseMm"] = mean(120)-mean(124)
        if save:
            c.currentTime(30)
            c.select(output())
            c.viewFit("persp")
            c.currentTime(0)
            c.file(rename=(root/"scenes"/(tag+".mb")).as_posix())
            c.file(save=True,type="mayaBinary",force=True)
    else:
        row['status']=rec['status']
    with dest.open('x', encoding="utf-8") as f:
        json.dump(row,f,allow_nan=False,indent=2)
    print(tag,row.get('heights',row.get('status')),flush=True)
    return row


def study(root,case,gap,suffix,sub=8):
    cloth, grab = setup(gap,case,sub)
    if grab is None:
        solve(root,cloth,case+suffix,gap)
        return
    assert not solve(root,cloth,"bind"+suffix,gap,False)['code']
    c.currentTime(15)
    preview=json.loads(c.pyrRebindConstraint(constraint=grab))
    c.pyrRebindConstraint(constraint=grab,confirm=preview["token"])
    assert c.getAttr(grab+".bindFrame")==15
    for tag,end in (("muted",120),("keep",120),("handoff",45)):
        c.setAttr(grab+".muteStrength",tag=="muted")
        c.cutKey(grab+".strength",clear=True)
        key(grab+".strength",[(0,0),(15,0),(17,1),(end-5,1),(end,0),(139,0)])
        c.currentTime(0)
        solve(root,cloth,tag+suffix,gap)


def main():
    root = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics as pp
        pp.load_plugin()
        print("Module",pp._module_root(),flush=True)
        maya_directory(root)
        for arg in sys.argv[1:]:
            case, um, *options = arg.split("-")
            sub = int(options[0][1:]) if options and options[0].startswith("s") else 8
            if (options and options != ["s"+str(sub)]) or sub not in (4,8,16):
                raise ValueError("Use case-gapUm with optional -s4, -s8 or -s16")
            assert case in ("free","zero","one","still","driven","wide","diagonal")
            study(root,case,float(um)/1000,arg[len(case):],sub)
    finally:
        standalone.uninitialize()


if __name__=="__main__":
    main()
