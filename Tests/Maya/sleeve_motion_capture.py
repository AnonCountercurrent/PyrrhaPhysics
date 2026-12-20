"""Capture 120 consecutive evaluated frames on the real, independently solved return path."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from maya import cmds, standalone

from fixture import only
from sleeve_basis import checked, require
from sleeve_rig import read_pose

FRAMES = list(range(24, 144))


def run(project, report, receipt):
    from pyrrha_physics import poses
    reference = json.loads(checked(project/"data"/report/"evaluation.json", receipt))["results"]["Return90"]["input"]
    path = project/reference["sample"]
    held = json.loads(checked(path, reference["sampleSha256"]))
    folder = path.parent
    meta = json.loads((folder.parent/"solve.json").read_bytes())
    version = meta["versions"]["Return90"]
    scene = project/version["scene"]
    signature = sha256(scene.read_bytes()).hexdigest()
    require(version["verified"] and version["allPoints"] and version["job"] == held["cache"]
            and meta["start"] == 0 and meta["end"] == 600 and meta["fps"] == 30, "Wrong physical take")
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(scene.as_posix(), open=True, force=True, prompt=False)
    cache = only("pyrCache")
    controls = []
    start = perf_counter()
    for frame in FRAMES:
        cmds.currentTime(frame)
        require(cmds.getAttr(cache+".outStatus") == "cache" and
                cmds.getAttr(cache+".boundOutputHash") == version["outputHash"], "Invalid playback")
        controls.append(read_pose())
    require(all(max(abs(x-y) for x, y in zip(controls[t-FRAMES[0]], v)) < 1.e-7 for t, v in
            [(24, (0, 0, 0)), (55, (120, 0, 0)), (72, (90, 0, 0))]), "Different control path")
    playback = perf_counter()-start
    start = perf_counter()
    snap = poses.capture(meta["cloth"], FRAMES, target=meta["target"], denominator=7, width=1024, height=1024)
    elapsed = perf_counter()-start
    key = snap.parent.name
    doc = json.loads(snap.read_bytes())
    baseline = project/"data"/"pyrrha"/"bakes"/held["snapshot"]/"snapshot.json"
    origin = json.loads(checked(baseline, held["sha256"]))
    require(doc["frames"] == FRAMES and doc["id"] == key and
            all(doc[k] == origin[k] for k in ("layoutSha256", "source", "receiver", "texture", "fps")),
            "Changed cloth, target identity, UV or bind pose")
    require(cmds.currentTime(query=True) == FRAMES[-1] and sha256(scene.read_bytes()).hexdigest() == signature,
            "Scene or time changed")
    result = dict(take=held["take"], pose="Return90", cache=version["job"], snapshot=key, segments=7,
                  frames=FRAMES, controls=controls, sha256=sha256(snap.read_bytes()).hexdigest(),
                  scene=version["scene"], sceneSha256=signature, score=report, scoreSha256=receipt,
                  captureSeconds=elapsed, playbackSeconds=playback, bytes=sum(
                      p.stat().st_size for p in snap.parent.iterdir() if p.is_file()))
    file = folder/("motion-"+uuid4().hex[:8]+".json")
    with file.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print("MOTION", file.name, sha256(file.read_bytes()).hexdigest(), key, playback, elapsed, result["bytes"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("report")
    p.add_argument("receipt")
    options = p.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve(), **vars(options))
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
