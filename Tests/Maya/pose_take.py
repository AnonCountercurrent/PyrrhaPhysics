"""Capture representative poses from a reviewed test scene through the Maya plug-in."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from maya import cmds, standalone

from fixture import only, output
from sequence_test import same_scene
from wrap import wrapped, original


def measure(args):
    from pyrrha_physics import poses
    project = Path(args.project).resolve()
    cmds.workspace(project.as_posix(), openWorkspace=True)
    scene = project / "scenes" / args.checked / "Display.mb"
    original_file = sha256(scene.read_bytes()).hexdigest()
    cmds.file(scene.as_posix(), open=True, force=True)
    w = only("pyrWrap")
    cache = only("pyrCache")
    manifest = project / cmds.getAttr(cache + ".manifestPath")
    current_result = manifest.read_bytes()
    cmds.currentTime(31.25)
    cmds.select(wrapped(w) + ".vtx[1:3]", replace=True)
    before = same_scene()
    folder = project / "data" / ("PoseTake_" + uuid4().hex[:12])
    folder.mkdir()
    print("Report", folder, flush=True)
    report = dict(checked=args.checked, frames=args.frames, result=json.loads(current_result)["outputHash"],
                  originalFile=original_file, cases={})
    for kind, mesh in (("low", wrapped(w)), ("skin", original(w))):
        settings = dict(receive_input=kind == "skin", denominator=args.denominator,
                        width=args.size, height=args.size, bits=args.bits, padding=args.padding,
                        invert_green=args.invert_green)
        t0 = perf_counter()
        desc = poses.preview(w, args.frames, **settings)
        preview = perf_counter()-t0
        assert desc["source"]["shapeId"] == cmds.ls(output(), uuid=True)[0]
        assert desc["receiver"]["shapeId"] == cmds.ls(mesh, uuid=True)[0]
        assert desc["receiver"]["wrapId"] == cmds.ls(w, uuid=True)[0]
        assert desc["source"]["outputHash"] == report["result"]
        assert same_scene() == before
        job = poses.Capture(w, args.frames, **settings)
        times = []
        try:
            start = perf_counter()
            assert job.begin() == dict(desc, id=job.token)
            begin = perf_counter()-start
            for k in range(len(args.frames)):
                tick = perf_counter()
                assert job.step() == k+1
                times.append(perf_counter()-tick)
            tick = perf_counter()
            path = job.finish()
            finish = perf_counter()-tick
            total = perf_counter()-start
        finally:
            job.cancel()
        assert same_scene() == before
        assert path.parent.name == job.token
        data = json.loads(path.read_bytes())
        assert data["frames"] == args.frames
        assert data["source"]["outputHash"] == report["result"]
        report["cases"][kind] = dict(snapshot=job.token, sha256=sha256(path.read_bytes()).hexdigest(),
                                    preview=preview, begin=begin, samples=times, finish=finish,
                                    total=total, denominator=desc["denominator"])
        print(kind, job.token, desc["denominator"], round(total, 3), round(max(times), 4), flush=True)
    assert current_result == manifest.read_bytes()
    assert sha256(scene.read_bytes()).hexdigest() == original_file
    (folder / "take.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("PASS", folder.name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checked")
    parser.add_argument("--frames", type=int, nargs="+",
                        default=[0, 20, 25, 40, 55, 60, 80, 85, 87, 90, 96, 120])
    parser.add_argument("--project", default=os.environ.get("PYRRHA_TEST_PROJECT"))
    parser.add_argument("--denominator", type=int)
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--bits", type=int, default=16)
    parser.add_argument("--padding", type=int, default=8)
    parser.add_argument("--invert-green", action="store_true")
    config = parser.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        measure(config)
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
