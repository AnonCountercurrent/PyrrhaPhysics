"""Follow-goal counterfactual, including the return path and a save/reopen."""
from maya import cmds
from maya.api import OpenMaya as om

from fixture import run
from sleeve_check import current, digest
from sleeve_rig import animate, character, keys, read_pose, surface


def world(node):
    return tuple(cmds.xform(node,q=True,matrix=True,worldSpace=True))


def values():
    return dict(low=current("Knit"),body=current("Body"),high=current("Knit_Physical"),
                wrist=world("Left_Wrist"),grip=world("Left_Grip"))


def verify(reference,pattern,travel):
    maximum = 0.
    for t,expected in reference.items():
        cmds.currentTime(t)
        actual = values()
        for k in ("low","body","wrist","grip"):
            assert actual[k]==expected[k],(k,t)
        if t == 0:
            assert actual["high"]==expected["high"]
        pose = read_pose()
        direction = om.MVector(*world("Left_Elbow")[:3]).normal()
        slide = -direction*(.1*travel*pose[0]/120)
        low = surface("Knit").getPoints(om.MSpace.kWorld)
        high = surface("Knit_Physical").getPoints(om.MSpace.kWorld)
        # The complete cuff shares one vector, including the pattern seam.
        for i,(side,s,k) in enumerate(pattern.tags):
            if side == 1 and 35.<s<55.:
                continue
            delta = high[i]-low[i]
            target = slide if side==1 and s>=55. else om.MVector()
            maximum = max(maximum,(delta-target).length())
    assert maximum < 1e-4,maximum
    return maximum


def test(project):
    travel = 50.
    reference = {}
    character(n=2)
    animate(keys("Return90"))
    hashes = {node:digest(node) for node in ("Body","Knit","Knit_Physical")}
    for t in (0,24,31,40.5,45,55,61.25,66,72,120):
        cmds.currentTime(t)
        reference[t] = values()
    scene = character(n=2,travel_mm=travel)
    pattern = scene["low"]["pattern"]
    animate(keys("Return90"))
    errors = [verify(reference,pattern,travel)]
    path = project/"Slide.mb"
    cmds.file(rename=path.as_posix())
    cmds.file(save=True,type="mayaBinary")
    cmds.file(new=True,force=True)
    cmds.file(path.as_posix(),open=True,force=True)
    assert hashes=={node:digest(node) for node in hashes}
    errors.append(verify(reference,pattern,travel))
    cmds.currentTime(72)
    returned = values()
    animate(keys("Flex90"))
    cmds.currentTime(72)
    assert returned==values()
    print("Slide test, maximum vector error (mm)",max(errors)*10)


if __name__=="__main__":
    run(test)
