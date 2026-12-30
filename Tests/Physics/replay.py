"""Replay a verified capture with explicit tolerances into an isolated experiment."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import shutil
import subprocess
import time


def table(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1<<20), b""):
            digest.update(block)
    return digest.hexdigest()


def compare(folder, reference):
    steps = table(folder/"steps.csv")
    output = folder/"poses.bin"
    peak = max(steps, key=lambda r: int(r["iterations"]))
    info = dict(total_iterations=sum(int(r["iterations"]) for r in steps),
                peak_iterations=int(peak["iterations"]),
                peak_step=int(peak["step"]),
                solve_seconds=sum(float(r["seconds"]) for r in steps),
                sha256=file_hash(output))
    contacts = folder/"contact.csv"
    if contacts.exists():
        rows = table(contacts)
        info.update(tracking_mm=1000*max(float(r["tracking_m"]) for r in rows),
                    visible_margin_mm=1000*min(float(r["target_margin_m"]) for r in rows),
                    proxy_margin_mm=1000*min(float(r["proxy_margin_m"]) for r in rows))
    if reference:
        source = json.loads((reference/"result.json").read_text(encoding="utf-8"))
        with (reference/"output"/"positions.bin").open("rb") as ref, output.open("rb") as data:
            frames = []
            size = source["vertexCount"]*12
            for index, digest in enumerate(source["frameHashes"]):
                a,b = ref.read(size), data.read(size)
                assert len(a)==len(b)==size and hashlib.sha256(a).hexdigest()==digest
                errors = [1e6*sum((x-y)**2 for x,y in zip(p,q))
                          for p,q in zip(struct.iter_unpack("<fff",a),struct.iter_unpack("<fff",b))]
                frames.append(dict(frame=source["startFrame"]+index, max_mm=math.sqrt(max(errors)),
                                   rms_mm=math.sqrt(sum(errors)/len(errors))))
            assert not ref.read(1) and not data.read(1)
        (folder/"change.json").write_text(json.dumps(frames,indent=2))
        info.update(same=info["sha256"]==source["outputHash"],
                    first_frame_mm=frames[0]["max_mm"],
                    peak_change=max(frames,key=lambda f:f["max_mm"]),
                    median_rms_mm=sorted(f["rms_mm"] for f in frames)[len(frames)//2])
    return info


def launch(cmd, env, stream, sample_path):
    # This is shared device usage, sampled at 250 ms, including other processes.
    tool = shutil.which("nvidia-smi")
    meter = None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with sample_path.open("xb") as samples:
        if tool:
            meter = subprocess.Popen([tool,"--query-gpu=index,memory.used,memory.total",
                                      "--format=csv,noheader,nounits","--loop-ms=250"],
                                     stdout=samples,stderr=subprocess.DEVNULL,creationflags=flags)
        try:
            start = time.monotonic()
            code = subprocess.call(list(map(str,cmd)),env=env,stdout=stream,
                                   stderr=subprocess.STDOUT,timeout=7200,creationflags=flags)
            elapsed = time.monotonic()-start
        finally:
            if meter:
                meter.terminate()
                meter.wait(timeout=10)
    readings = {}
    for line in sample_path.read_text().splitlines():
        try:
            device, used, total = map(int,line.split(","))
        except ValueError:
            continue
        readings.setdefault(device,[]).append(used)
    return code, elapsed, {i:dict(first=v[0],peak=max(v),delta=max(v)-v[0],samples=len(v))
                           for i,v in readings.items()}


def sweep(exe, sdk, capture, root, cases):
    root.mkdir(parents=True)
    modules = sdk/"Release"/"bin"
    dependencies = sdk/"vcpkg_installed/x64-windows/bin"
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(modules), str(dependencies), env["PATH"]])
    target = capture/"job.json"
    original = file_hash(target)
    fingerprint = json.loads(target.read_text(encoding="utf-8"))["inputHash"]
    reference = capture if (capture/"result.json").is_file() else None
    summary = {}
    for index, case in enumerate(cases):
        args = case.split(",")
        if len(args)==3:
            args.append("diag")
        if len(args) not in (4, 5, 6) or (len(args) >= 5 and args[4] not in ("predict", "cold")):
            raise ValueError("Expected tolerances, minimum iterations, method, optional mode and limit.")
        if len(args) == 6:
            minimum, limit = int(args[2]), int(args[5])
            if not (1 <= limit <= 320 and 0 <= minimum <= limit):
                raise ValueError("Select a Newton limit from 1 to 320 and at least the minimum.")
        if args[3] not in ("diag", "mas"):
            raise ValueError("Select diag or mas.")
        name = "case-{:02}".format(index)
        out = root/name
        log = root/(name+".log")
        with log.open("xb") as stream:
            cmd = [exe, modules, target, out, *args]
            code, duration, device = launch(cmd,env,stream,root/(name+"-device.csv"))
        info = dict(settings=case, input_hash=fingerprint, exit_code=code,
                    seconds=duration,shared_device_mib=device)
        if code:
            info["error"] = log.read_bytes()[-1100:].decode("utf-8","replace")
        else:
            info.update(compare(out, reference))
            timing = table(out/"timings.csv")
            info["timings"] = {key:float(value) for key,value in timing[0].items()}
            assert math.isclose(info["timings"]["advance"],info["solve_seconds"],rel_tol=1e-7)
        summary[name] = info
        (root/"summary.json").write_text(json.dumps(summary,indent=2))
        assert file_hash(target) == original
        print(name, info, flush=True)
    if any(r["exit_code"] for r in summary.values()):
        raise RuntimeError("At least one profile did not complete. See the experiment summary.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("executable", type=Path)
    cli.add_argument("sdk", type=Path)
    cli.add_argument("capture", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("settings", nargs="+", help="velocity_tolerance,linear_tolerance,min_iterations[,diag|mas[,cold|predict[,max_iterations]]]")
    args = cli.parse_args()
    sweep(args.executable.resolve(),args.sdk.resolve(),args.capture.resolve(),
          args.output.resolve(),args.settings)
