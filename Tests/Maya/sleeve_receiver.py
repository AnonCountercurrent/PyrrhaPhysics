"""Capture a real long-sleeve preview into a separate receiver stream."""
import argparse
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from maya import cmds, standalone

from clip_preview_test import status
from sleeve_basis import checked, require, sample
from sleeve_clip_audit import state
from sleeve_motion_basis import create, jump, read, sha
from wrap import shape


def capture(task, clip, preview):
    key = uuid4().hex
    cloth = cmds.ls(clip["source"]["clothId"],type="pyrCloth")
    require(len(cloth)==1,"Wrong cloth")
    cmd = cmds.pyrCaptureFitClip
    options = dict(cloth=cloth[0],target=preview["receiver"],preview=preview["shape"],
                   clipId=clip["id"],manifestHash=task["proof"]["manifestSha256"])
    before = state()
    start = perf_counter()
    try:
        begin = json.loads(cmd(begin=key,**options))
        opened = perf_counter()
        require(begin["total"]==953 and begin["capture"]["id"]==key,"Invalid capture")
        times = []
        for i in range(begin["total"]):
            clock = perf_counter()
            require(cmd(sample=key)==i+1,"Missing sample")
            times.append(perf_counter()-clock)
            if i%160==0:
                print(i, "seconds", perf_counter()-opened, flush=True)
        closing = perf_counter()
        response = json.loads(cmd(finish=key))
        end = perf_counter()
    except Exception:
        cmd(abort=key)
        raise
    desc = response.pop("capture")
    require(response==task["facts"] and before==state(),"Changed scene or review")
    require(desc["id"]==key and desc["readerId"]==cmds.ls(preview["reader"],uuid=True)[0]
            and desc["previewId"]==cmds.ls(preview["shape"],uuid=True)[0]
            and desc["maxErrorMm"]<=.001,"Different preview identities or points")
    splits = {"keys":times[::8],"interior":[v for i,v in enumerate(times) if i%8]}
    stats = {k:{"p95":sorted(v)[int(len(v)*.95)], "max":max(v)} for k,v in splits.items()}
    stats.update(open=opened-start, close=end-closing, capture=end-start)
    return desc, stats


def save(project, preview, receipt, key):
    directory = project/"scenes"/key
    directory.mkdir()
    cmds.file(rename=(directory/"Receiver.mb").as_posix())
    for name in ("Knit", "Knit_Physical"):
        cmds.setAttr(name+".visibility", False)
    cmds.playbackOptions(minTime=24,maxTime=143,animationStartTime=24,animationEndTime=143)
    cmds.select(clear=True)
    jump(55)
    scene = Path(cmds.file(save=True,type="mayaBinary")).resolve()
    cmds.file(new=True,force=True)
    cmds.file(scene.as_posix(),open=True,force=True,prompt=False)
    require(cmds.ls(preview["reader"],uuid=True)==[receipt["readerId"]] and
            cmds.ls(preview["shape"],uuid=True)==[receipt["previewId"]],"Lost preview on reopen")
    return scene


def run(project, path, digest):
    task, evidence, clip, folder, source, _ = read(project,path,digest)
    cmds.file(source.as_posix(),open=True,force=True,prompt=False)
    jump(0)
    preview = create(task,clip)
    status(preview,"outside")
    cmds.select(preview["receiver"]+".vtx[10:12]",replace=True)
    receipt, seconds = capture(task,clip,preview)
    status(preview,"outside")
    print(receipt,seconds,flush=True)
    out = project/"data"/"pyrrha"/"clipReceivers"/receipt["id"]
    index = json.loads(checked(out/"receiver.json",receipt["sha256"]))
    require(index["clipSha256"]==preview["manifestSha256"] and index["bytesPerFrame"]==395092
            and len(index["samples"])==120,"Unexpected preview records")
    name = "SleeveReceiver_"+uuid4().hex[:12]
    dest = project/"data"/name
    dest.mkdir()
    scene = save(project,preview,receipt,name)
    rows = []
    for t in (143,24,35,55,48,72,56,54,37,100,45):
        jump(t)
        status(preview,"clip")
        data = sample(shape(preview["shape"]))
        file = "reloaded-%04d.bin"%t
        with (dest/file).open("xb") as stream:
            stream.write(data)
        rows.append(dict(frame=t,file=file,sha256=sha(data)))
    checked(source,evidence["sceneSha256"])
    report = dict(version=1,task=path.relative_to(project).as_posix(),taskSha256=digest,
                  scene=scene.relative_to(project).as_posix(),sceneSha256=sha(scene.read_bytes()),
                  package=folder.relative_to(project).as_posix(),preview=preview,receiver=receipt,
                  seconds=seconds,reopened=rows)
    data = (json.dumps(report,indent=2,allow_nan=False)+"\n").encode()
    with (dest/"capture.json").open("xb") as stream:
        stream.write(data)
    print(name,sha(data),receipt["id"])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("path",type=Path)
    parser.add_argument("digest")
    args=parser.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        root=Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        cmds.workspace(root.as_posix(),openWorkspace=True)
        run(root,args.path.resolve(),args.digest)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
