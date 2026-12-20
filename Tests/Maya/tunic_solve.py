"""Run paired and single-garment controls with a shared, cached grab binding."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from contact_records import records
from hem_rig import dag
from performance import Timings
from pressure_solve import save, stamp
from sleeve_solve import open_scene
from tasks import wait_for
from tunic_rig import fixture, grip, uid


def evidence(folder):
    return {p.name:stamp(p) for p in folder.iterdir() if p.is_file() and
            (p.suffix in (".json", ".csv") or p.name == "contact-failure.bin")}


def verify_mesh(doc, member, cache, folder):
    count = doc["vertexCount"]
    assert count == member["vertices"]
    assert cmds.getAttr(cache+".boundOutputHash") == doc["outputHash"]
    assert cmds.getAttr(cache+".boundClothId") == doc["clothId"] == member["clothId"]
    assert doc["topologyHash"] == member["topologyHash"]
    destination = dag(member["result"])
    error = 0.
    with (folder/doc["positions"]["path"]).open("rb") as stream:
        for t in range(doc["endFrame"], -1, -1):
            cmds.currentTime(t)
            values = om.MFnMesh(destination).getPoints(om.MSpace.kWorld)
            assert len(values) == count and cmds.getAttr(cache+".outStatus") == "cache"
            stream.seek(12*t*count)
            block = stream.read(12*count)
            assert len(block) == 12*count and sha256(block).hexdigest() == doc["frameHashes"][t]
            for p, (x,y,z) in zip(values, struct.iter_unpack("<fff", block)):
                error = max(error, abs(p.x-100*x), abs(p.y-100*y), abs(p.z-100*z))
    assert error < 1.e-4, error
    return dict(componentMm=10*error, samples=(doc["endFrame"]+1)*count)


class Shot:
    def __init__(self, settings, prefix):
        from pyrrha_physics import tasks, runtime
        self.project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        assert (self.project/"workspace.mel").is_file()
        cmds.workspace(self.project.as_posix(), openWorkspace=True)
        self.stem = prefix+"_"+uuid4().hex[:12]
        self.directory = self.project/"data"/self.stem
        self.scenes = self.project/"scenes"/self.stem
        self.directory.mkdir()
        self.scenes.mkdir()
        self.jobs = self.project/"cache"/"pyrrha"
        self.path = self.directory/"shot.json"
        self.worker = runtime.location()/"PyrrhaCudaWorker.exe"
        self.task = tasks.instance()
        self.report = dict(version=1, id=self.stem, settings=vars(settings),
                           workerSha256=stamp(self.worker), versions=[])
        print("Shot", self.stem, flush=True)

    def checkpoint(self):
        temp = self.directory/"writing.tmp"
        with temp.open("xb") as stream:
            stream.write((json.dumps(self.report, indent=2, allow_nan=False)+"\n").encode("utf8"))
        temp.replace(self.path)

    def identify(self, garments, check):
        self.report.update(preflight=check, members=check["members"])
        for m,g in zip(self.report["members"], garments):
            m.update(hem=g["hem"], collar=g["collar"], skin=uid(g["shirt"]+"_skin"))
        self.report["colliders"] = {uid(v):k for k,v in garments[0]["colliders"].items()}
        self.checkpoint()

    def names(self):
        members = self.report["members"]
        names = [m["cloth"] for m in members]
        assert all(uid(name) == m["clothId"] for name,m in zip(names, members))
        return names

    def reopen(self, saved):
        path = self.scenes/saved["scene"]
        assert stamp(path) == saved["sceneSha256"]
        open_scene(path)
        self.names()

    def save(self, name, moment):
        cmds.select(clear=True)
        cmds.currentTime(moment)
        path = self.scenes/(name+".mb")
        return dict(scene=path.name, sceneSha256=save(path))

    def evaluate(self, item, first, second=None):
        from pyrrha_physics import scene
        task = self.task
        directory = self.directory/item["name"]
        directory.mkdir()
        scene.choose(first)
        with Timings(task, directory, item):
            if second:
                task.start_layers(first, second)
            else:
                task.start(physics=True)
            folder = task.directory
            item["job"] = folder.name
            print("Started", item["name"], folder.name, flush=True)
            self.checkpoint()
            wait_for(task, 3600000)
        item.update(phase=task.phase, message=task.message, evidence=evidence(folder))
        if second:
            item["combined"] = evidence(folder/"simulation") if (folder/"simulation").is_dir() else {}
        assert task.phase in ("complete", "failed"), item
        print(item["name"], item["phase"], round(item["capture_and_solve_seconds"],3), task.message, flush=True)
        self.checkpoint()
        return folder

    def verify(self, entry):
        from pyrrha_physics import scene
        self.reopen(entry)
        names = self.names()
        self.task.start_layers(*names, compare=True)
        wait_for(self.task, 360000)
        assert self.task.phase == "checked", self.task.message
        actual = self.task.layers.fingerprints
        entry["verification"] = []
        for m, job in zip(self.report["members"], entry["jobs"]):
            folder = self.jobs/job
            doc = json.loads((folder/"result.json").read_bytes())
            assert actual[m["clothId"]] == doc["inputHash"]
            cache = scene.cache_for(m["cloth"])
            assert cmds.getAttr(cache+".manifestPath") == (folder/"result.json").relative_to(self.project).as_posix()
            assert (cmds.getAttr(cache+".layerGroup") or "") == entry.get("job", "")
            values = verify_mesh(doc, m, cache, folder)
            diagnostic = self.jobs/entry["job"]/"simulation" if entry.get("job") else None
            values.update(inputHash=doc["inputHash"], outputHash=doc["outputHash"],
                          collisionBytes=records(folder, diagnostic), evidence=evidence(folder))
            entry["verification"].append(values)
        self.checkpoint()

    def solve(self, name, moment, singles=False, **meta):
        from pyrrha_physics import scene
        names = self.names()
        def bindings():
            return [(cmds.getAttr(scene.cache_for(n)+".manifestPath") or "") for n in names]
        data = dict(name=name, previous=bindings(), source=self.save(name+"_Input", moment), **meta)
        self.report["versions"].append(data)
        group = self.evaluate(data, *names)
        assert bindings() == data["previous"]
        if data["phase"] == "failed":
            assert not (group/"complete.json").exists()
            self.reopen(data["source"])
            assert bindings() == data["previous"]
            return data
        result = self.task.layers.result
        data.update(jobs=self.task.layers.jobs, closest=result.closest())
        assert result.garments() == tuple(names)
        assert cmds.pyrAttachLayers(result.path.relative_to(self.project).as_posix(), cloth=names[0]) == group.name
        data.update(self.save(name, moment))
        self.verify(data)
        if singles:
            # Reuse the first input with two independent solves. Record a
            # scene for inspection without attaching either half of a pair.
            self.reopen(data["source"])
            pair = data["independent"] = dict(parts=[], jobs=[])
            for i,n in enumerate(names):
                part = dict(name=name+("Outer" if i == 0 else "Inner"))
                pair["parts"].append(part)
                job = self.evaluate(part,n)
                assert bindings() == data["previous"] and part["phase"] == "complete", part
                doc = json.loads((job/"result.json").read_bytes())
                assert doc["inputHash"] == data["verification"][i]["inputHash"]
                pair["jobs"].append(job.name)
            if cmds.getAttr(scene.cache_for(names[0])+".layerGroup"):
                cmds.pyrDetachLayers(cloth=names[0])
            for n, job in zip(names, pair["jobs"]):
                cmds.pyrAttachCache("cache/pyrrha/{}/result.json".format(job), cloth=n)
            pair.update(self.save(name+"Separate", moment))
            self.verify(pair)
            self.reopen(data)
        return data

    def finish(self):
        assert stamp(self.worker) == self.report["workerSha256"]
        self.report["complete"] = True
        self.checkpoint()
        print("Finished", self.stem, stamp(self.path), flush=True)


def run(opt):
    shot = Shot(opt, "Tunic")
    garments, check = fixture(opt.segments, opt.substeps, opt.end, opt.still)
    shot.identify(garments, check)
    reference = shot.solve("Drape", 20)
    assert reference["phase"] == "complete", reference["message"]
    shot.report.update(grip=grip(garments[0]), bound=shot.save("Bound", 20))
    shot.checkpoint()
    for active, name in ((False, "Free"), (True, "Lift")):
        shot.reopen(shot.report["bound"])
        if not active:
            cmds.keyframe("Left_Grab.strength", edit=True, absolute=True, valueChange=0.)
        assert cmds.getAttr("Left_Grab.strength", time=60) == int(active)
        assert cmds.getAttr("Left_Grab.strength", time=85) == 0
        shot.solve(name, 65, singles=not opt.joint_only, grab=active)
    shot.finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--segments", type=int, choices=(1,2,3,4), default=1)
    parser.add_argument("--substeps", type=int, default=6)
    parser.add_argument("--end", type=int, default=120)
    parser.add_argument("--still", action="store_true")
    parser.add_argument("--joint-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.substeps <= 128 or not 120 <= args.end <= 900:
        parser.error("Invalid shot")
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(args)
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
