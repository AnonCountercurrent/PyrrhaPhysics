"""Open the real verified sleeve source and check the receiver, targets and timing."""
import argparse
from array import array
from hashlib import sha256
import json
from math import sqrt
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from sleeve_basis import require, checked
from sleeve_rig import surface


def source(project, path, stamp, take):
    from pyrrha_physics import worker_path
    root = project/"data"
    require(path.resolve().parent.parent == root and Path(take).name == take, "Choose this test project")
    verified = json.loads(checked(path, stamp))
    proof = verified["proof"]
    require(proof["accepted"] and proof["verified"] and verified["motion"]["compared"] == 953,
            "Pin a complete motion replay")
    worker = worker_path().with_name("PyrrhaFitWorker.exe")
    checked(worker, verified["workerSha256"])
    folder = root/"pyrrha"/"fitClips"/proof["id"]
    require(folder.relative_to(project).as_posix() == verified["package"], "Different clip folder")
    meta = json.loads(checked(folder/"clip.json", proof["manifestSha256"]))
    registration = json.loads((root/take/"solve.json").read_bytes())
    original = registration["versions"]["Return90"]
    require(original["verified"] and original["job"] == meta["source"]["jobId"] and
            original["outputHash"] == meta["source"]["outputHash"], "Different source result")
    scene = project/"scenes"/take/"Return90.mb"
    require(scene.relative_to(project).as_posix() == original["scene"], "Unexpected source scene")
    cmds.file(scene.as_posix(), open=True, force=True, prompt=False)
    args = dict(cloth=registration["cloth"], target="Knit", clipId=proof["id"], manifestHash=proof["manifestSha256"])
    return scene, args, meta


def state():
    return [cmds.currentTime(q=True), cmds.ls(sl=True, long=True, flatten=True),
            cmds.listHistory("Knit"), cmds.undoInfo(q=True, undoName=True), cmds.file(q=True, modified=True)]


def audit(options):
    cmd = cmds.pyrCheckFitClip
    token = uuid4().hex
    start = perf_counter()
    info = json.loads(cmd(begin=token, midpoints=True, **options))
    elapsed = [perf_counter()-start]
    try:
        require(info["total"] == 953 and info["completed"] == 0, "Wrong initial count")
        for j in range(info["total"]):
            tick = perf_counter()
            require(cmd(sample=token) == j+1, "Wrong progress")
            elapsed.append(perf_counter()-tick)
        tick = perf_counter()
        result = json.loads(cmd(finish=token))
        elapsed.append(perf_counter()-tick)
    except Exception:
        cmd(abort=token)
        raise
    return result, dict(total=perf_counter()-start, begin=elapsed[0], finish=elapsed[-1],
                        worstSlice=max(elapsed[1:-1]), medianSlice=sorted(elapsed[1:-1])[476],
                        p95Slice=sorted(elapsed[1:-1])[905])


def sample(time):
    cmds.currentTime(time, update=True)
    require(abs(cmds.currentTime(q=True)-time) < 1e-8, "Unexpected playback time")
    return array("f", (v*.01 for p in surface("Body").getPoints(om.MSpace.kWorld)
                       for v in (p.x, p.y, p.z)))


def check_witness(doc, ref):
    point = ref["worst"]
    t = point["time"]
    steps = doc["trajectory"]["substeps"]
    dt = .5/steps
    i = round((t-dt-doc["request"]["firstFrame"])*steps)
    require(i > 0, "Unexpected midpoint")
    a, b, c = [sample(time) for time in (t-dt, t+dt, t)]
    for k, frame in enumerate((a, b), i-1):
        require(sha256(frame.tobytes()).hexdigest() == doc["intervals"][k]["targetSha256"][0],
                "Maya playback and target digest disagree")
    d, vertex = max((sqrt(sum((c[i+j]-.5*(a[i+j]+b[i+j]))**2 for j in range(3)))*1000, i//3)
                    for i in range(0, len(a), 3))
    require(vertex == point["vertex"] and abs(d-ref["maxDeviationMm"]) < 1e-9, "Wrong curve witness")
    return dict(vertex=vertex, deviationMm=d, time=t)

def run(project, path, digest, take):
    scene, options, meta = source(project, path, digest, take)
    old = sha256(scene.read_bytes()).hexdigest()
    cmds.currentTime(54.125)
    cmds.select("Knit.vtx[1021]")
    before = state()
    facts, cost = audit(options)
    require(state() == before, "Audit modified scene")
    instant = perf_counter()
    again = json.loads(cmds.pyrCheckFitClip(checkOnly=True, midpoints=True, **options))
    cost["full"] = perf_counter()-instant
    require(again == facts and state() == before, "Different synchronous audit")
    require(facts["sceneChecked"] and facts["integerFrames"] == 120 and facts["targets"] == 1
            and facts["completed"] == 953 and facts["midpoints"]["samples"] == 952, "Missing evidence")
    direct = check_witness(meta, facts["midpoints"])
    checked(scene, old)
    report = dict(version=1, source=path.resolve().relative_to(project).as_posix(), sha256=digest,
                  scene=scene.relative_to(project).as_posix(), sceneSha256=old, facts=facts,
                  seconds=cost, normalTimeCheck=direct)
    folder = project/"data"/("sleeve-audit-"+uuid4().hex[:8])
    folder.mkdir()
    raw = (json.dumps(report, indent=2, allow_nan=False)+"\n").encode()
    with (folder/"audit.json").open("xb") as stream:
        stream.write(raw)
    print(facts, cost)
    print(folder.name, sha256(raw).hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("digest")
    p.add_argument("take")
    args = p.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        root = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        cmds.workspace(root.as_posix(), openWorkspace=True)
        run(root, **vars(args))
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
