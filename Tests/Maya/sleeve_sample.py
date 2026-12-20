"""Read selected poses of a verified sleeve cache, without changing the source scene."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

from maya import cmds, standalone


def capture(project, take, name, frames=(), size=1024):
    from pyrrha_physics import poses
    root = project/"data"/take
    assert root.parent==project/"data"
    meta = json.loads((root/"solve.json").read_bytes())
    entry = meta["versions"][name]
    assert entry["verified"] and entry["phase"]=="complete"
    job = project/"cache"/"pyrrha"/entry["job"]
    source = json.loads((job/"result.json").read_bytes())
    assert source["outputHash"]==entry["outputHash"] and source["inputHash"]==entry["reopenedHash"]
    cmds.file((project/entry["scene"]).as_posix(), open=True, force=True, prompt=False)
    n = meta["settings"]["segments"]
    assert n>1 and not meta["settings"]["minimum_mm"]
    frames = frames or [meta["end"]]
    current = cmds.currentTime(query=True)
    settings = dict(target="Knit",denominator=n,width=size,height=size)
    doc = poses.capture(meta["cloth"],frames,**settings)
    assert cmds.currentTime(query=True)==current
    index = json.loads(doc.read_bytes())
    assert index["frames"]==frames and index["source"]["vertices"]==meta["vertices"]
    key = doc.parent.name
    report = dict(take=take,pose=name,cache=entry["job"],snapshot=key,
                  sha256=sha256(doc.read_bytes()).hexdigest(),frames=frames,segments=n)
    path = root/name/("sample-"+uuid4().hex[:8]+".json")
    with path.open("x",encoding="utf-8") as out:
        json.dump(report,out,indent=2)
    print("CAPTURE",take,name,path.name,key,flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("take")
    p.add_argument("names",nargs="+")
    p.add_argument("--frames",nargs="+",type=int)
    p.add_argument("--size",type=int,default=1024)
    args = p.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        cmds.workspace(project.as_posix(),openWorkspace=True)
        for name in args.names:
            capture(project,args.take,name,args.frames,args.size)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
