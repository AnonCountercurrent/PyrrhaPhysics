"""Convert one project sequence in an isolated mayapy process."""
import argparse
import gc
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

if __package__ in (None, ""):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from pyrrha_sequence import Sequence


def maya_path(name):
    """Maya 2022 may decode a Unicode preference or Alembic path as ANSI."""
    path = Path(name).resolve()
    if os.name=="nt" and not str(path).isascii():
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(str(path),buf,len(buf))
        if 0<n<len(buf) and buf.value.isascii() and Path(buf.value).samefile(path):
            path = Path(buf.value)
        else:
            raise ValueError("Maya needs an ASCII or short path alias for this project")
    return path.as_posix()


def _identifier(name):
    if not re.fullmatch("[a-f0-9]{32}",name):
        raise ValueError("Expected a lowercase 32-digit hexadecimal identifier")
    return name


def _digest(path):
    checksum = sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda:file.read(1024*1024),b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def _json(data):
    return (json.dumps(data,indent=2,allow_nan=False)+"\n").encode("utf8")


def _inside(project, path):
    path.resolve().relative_to(project)
    return path


def _files(seq):
    names = [("motion.abc", False)]
    if seq.info["includeBindPose"]:
        names.append(("bind.abc", True))
    return names


def _validate_uv(mesh):
    missing = mesh.uv_ids.count(0xffffffff)
    if missing and (missing!=len(mesh.corners) or mesh.uv):
        raise ValueError("Map every face or use a mesh with no UV data")
    if mesh.uv and (not mesh.uv_set or any(ch in mesh.uv_set for ch in ";=/\\\r\n")):
        raise ValueError("Choose a simple UV set name for Alembic")


class Cancelled(Exception):
    pass


class Exchange:
    """The controller and the child process derive the same paths from two IDs."""
    def __init__(self, sequence, identifier=None):
        path = Path(sequence).resolve()
        self.source = path.parent if path.name=="sequence.json" else path
        self.source_id = _identifier(self.source.name)
        self.identifier = _identifier(identifier if identifier is not None else uuid4().hex)
        base = self.source.parent.parent
        if base.name!="pyrrha" or base.parent.name!="data" or self.source.parent.name!="sequences":
            raise ValueError("Choose a published sequence in the project's data/pyrrha/sequences directory")
        self.project = base.parent.parent
        self.work = _inside(self.project,base/"exchange-jobs"/self.identifier)
        self.output = _inside(self.project,base/"alembic"/self.identifier)
        self.pending = _inside(self.project,base/"alembic"/(".partial-"+self.identifier))
        self.last = -1
        self.phase = ""

    def arguments(self, space=None, tolerance_mm=0.001):
        # On Windows, Maya 2025 mayapy can corrupt non-ASCII argv before
        # Python runs. Keep both paths in a data argument, separate from code.
        paths = json.dumps([str(Path(__file__).resolve()), str(self.source)], ensure_ascii=True)
        launch = ("import json, runpy, sys; "
                  "sys.argv[:] = json.loads(sys.argv[1]) + sys.argv[2:]; "
                  "runpy.run_path(sys.argv[0], run_name='__main__')")
        args = ["-B","-c",launch,paths,"--id",self.identifier,
                "--tolerance-mm",str(tolerance_mm)]
        if space:
            args.extend(["--space",space])
        return args

    def cancel(self):
        if self.work.is_dir():
            (self.work/"cancel").touch()

    def status(self):
        return json.loads((self.work/"status.json").read_bytes())

    def checkpoint(self):
        if (self.work/"cancel").exists():
            raise Cancelled("Exchange cancelled before publication")

    def report(self, phase, **fields):
        status = dict(phase=phase,id=self.identifier,source=self.source_id,**fields)
        temp = self.work/"status.tmp"
        temp.write_bytes(_json(status))
        # Windows readers can briefly keep the previous status open.
        for attempt in range(21):
            try:
                os.replace(str(temp),str(self.work/"status.json"))
                break
            except PermissionError:
                if attempt==20:
                    raise
                time.sleep(0.01)
        self.phase = phase
        self.last = time.monotonic()

    def progress(self, phase, index, count, frame, reference):
        self.checkpoint()
        if phase!=self.phase or not index or index==count-1 or time.monotonic()-self.last>=0.1:
            self.report(phase,index=index,count=count,frame=frame,reference=reference)

    def prepare(self):
        if self.output.exists() or self.pending.exists():
            raise FileExistsError("Choose a new exchange identifier")
        self.work.mkdir(parents=True,exist_ok=False)
        self.report("start")

    def preferences(self):
        app = self.work/"preferences"
        app.mkdir()
        os.environ.update(MAYA_APP_DIR=maya_path(app),MAYA_SKIP_USERSETUP_PY="1",PYTHONNOUSERSITE="1")
        os.environ.pop("MAYA_MODULE_PATH",None)
        os.environ.pop("MAYA_SCRIPT_PATH",None)
        os.environ.pop("MAYA_PLUG_IN_PATH",None)

    def inspect(self, seq, folder, space, tolerance_mm):
        self.report("open")
        from maya import standalone
        self.checkpoint()
        started = time.monotonic()
        standalone.initialize(name="python")
        try:
            from maya import cmds
            from pyrrha_sequence.abc_check import verify
            version = cmds.about(version=True)
            records = {}
            for name,ref in _files(seq):
                self.checkpoint()
                path = folder/name
                original = _digest(path)
                checks = verify(maya_path(path),seq,space,ref,self.progress,tolerance_mm)
                if _digest(path)!=original:
                    raise ValueError("Exchange changed while being checked")
                records[name] = dict(sha256=original,bytes=path.stat().st_size,samples=checks)
            return records,version,time.monotonic()-started
        finally:
            try:
                from maya import cmds
                cmds.file(new=True,force=True)
            finally:
                standalone.uninitialize()

    def run(self, space=None, tolerance_mm=0.001, verify_existing=None):
        import alembic
        if not hasattr(alembic,"Abc"):
            raise RuntimeError("Run with mayapy and the bundled Alembic module")
        if not math.isfinite(tolerance_mm) or tolerance_mm<=0:
            raise ValueError("Specify a positive finite millimetre tolerance")
        self.checkpoint()
        manifest = _digest(self.source/"sequence.json")
        seq = Sequence(self.source)
        if seq.info["id"]!=self.source_id:
            raise ValueError("Sequence directory and identity do not match")
        _validate_uv(seq.mesh)
        files = _files(seq)
        if verify_existing:
            folder = self.output.parent/_identifier(verify_existing)
            _inside(self.project,folder)
            previous = published(folder,self.source_id,manifest)
            space = previous["space"]
            tolerance_mm = min(tolerance_mm,previous["toleranceMm"])
        else:
            folder = self.pending
            folder.mkdir(parents=True,exist_ok=False)
            space = space or seq.info["space"]
        if space not in ("world","object") or (space=="object" and seq.info["space"]!="object"):
            raise ValueError("Object export requires an object-space source sequence")
        if not verify_existing:
            from pyrrha_sequence import abc_stream
            prior = Path.cwd()
            try:
                os.chdir(str(folder))
                started = time.monotonic()
                for name,reference in files:
                    self.checkpoint()
                    abc_stream.write(name,seq,space,reference,self.progress)
                    gc.collect()
                elapsed = time.monotonic()-started
            finally:
                os.chdir(str(prior))
        records,version,checked = self.inspect(seq,folder,space,tolerance_mm)
        self.checkpoint()
        if _digest(self.source/"sequence.json")!=manifest:
            raise ValueError("Source sequence manifest changed during conversion")
        # Recheck the complete layout and all sample blocks before publication.
        Sequence(self.source)
        if verify_existing:
            rechecked = published(folder,self.source_id,manifest)
            if rechecked!=previous or set(previous["files"])!=set(records) or any(
                    previous["files"][name]["sha256"]!=record["sha256"] for name,record in records.items()):
                raise ValueError("Exchange changed while being checked")
            return folder
        summary = dict(format="pyrrha.alembic",version=1,id=self.identifier,
                       sequenceId=self.source_id,sequenceSha256=manifest,
                       source=seq.info["source"],target=seq.info["target"],mesh=seq.info["mesh"],
                       fps=seq.info["fps"],startFrame=seq.info["startFrame"],endFrame=seq.info["endFrame"],
                       bindFrame=seq.info["bindFrame"] if seq.info["includeBindPose"] else None,
                       units="cm",upAxis="Y",space=space,toleranceMm=tolerance_mm,
                       mayaVersion=version,files=records,readSeconds=checked,writeSeconds=elapsed)
        (folder/"exchange.json").write_bytes(_json(summary))
        if (folder/"exchange.json").stat().st_size>128*1024*1024:
            raise ValueError("Oversized exchange manifest. Choose a shorter range.")
        digest = _digest(folder/"exchange.json")
        (folder/"exchange.sha256").write_bytes((digest+"\n").encode("ascii"))
        motion = records["motion.abc"]["samples"]
        self.receipt = dict(sequenceHash=manifest,packageHash=digest,
                            worldErrorMm=max(r["worldErrorMm"] for r in motion),
                            changedTriangles=sum(not r["matchingTriangleOffsets"] for r in motion))
        if all("gapLowerMm" in r for r in motion):
            self.receipt["gapLowerMm"] = min(r["gapLowerMm"] for r in motion)
        self.checkpoint()
        if self.output.exists():
            raise FileExistsError("Exchange destination already exists")
        folder.rename(self.output)
        return self.output


def published(folder, sequence_id, source_hash):
    """Check the package and its link to a separately held source sequence."""
    info = verified_package(folder)
    if info["sequenceId"]!=sequence_id or info["sequenceSha256"]!=source_hash:
        raise ValueError("Wrong sequence identity")
    return info


def verified_package(folder):
    """Check the delivery's own hashes, even without access to the source."""
    folder = Path(folder).resolve()
    doc = _inside(folder,folder/"exchange.json")
    if doc.stat().st_size>128*1024*1024:
        raise ValueError("Oversized exchange manifest")
    content = doc.read_bytes()
    digest = (sha256(content).hexdigest()+"\n").encode("ascii")
    seal = _inside(folder,folder/"exchange.sha256")
    if seal.stat().st_size!=len(digest) or seal.read_bytes()!=digest:
        raise ValueError("Exchange manifest checksum failed")
    info = json.loads(content)
    if (info["format"]!="pyrrha.alembic" or info["version"]!=1 or
            info["id"]!=_identifier(folder.name)):
        raise ValueError("Wrong sequence or package identity")
    names = {"motion.abc"}
    if info["bindFrame"] is not None:
        names.add("bind.abc")
    if names!=set(info["files"]):
        raise ValueError("Unexpected Alembic archive list")
    for name in names:
        record = info["files"][name]
        path = _inside(folder,folder/name)
        if path.stat().st_size!=record["bytes"] or _digest(path)!=record["sha256"]:
            raise ValueError("Alembic checksum failed for "+name)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sequence",type=Path)
    parser.add_argument("--id")
    parser.add_argument("--space",choices=("world","object"))
    parser.add_argument("--tolerance-mm",type=float,default=0.001)
    parser.add_argument("--verify",help="ID of an existing exchange for the same sequence")
    args = parser.parse_args()
    job = Exchange(args.sequence,args.id)
    job.prepare()
    print("Exchange job",job.identifier,flush=True)
    try:
        job.preferences()
        folder = job.run(args.space,args.tolerance_mm,args.verify)
    except Cancelled as error:
        job.report("cancelled",message=str(error))
        return 2
    except Exception as error:
        job.report("failed",message=str(error))
        raise
    if args.verify:
        job.report("verified",package=folder.name)
    else:
        job.report("published",package=folder.name,**job.receipt)
    print("Verified" if args.verify else "Published",folder.name,flush=True)
    return 0


if __name__=="__main__":
    sys.exit(main())
