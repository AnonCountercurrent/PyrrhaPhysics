"""Benchmark private copies of immutable CUDA Worker captures, one process at a time.

Use the result only when the observing conditions are controlled. Peak GPU
memory is a sample of Windows per-process dedicated bytes, not an allocation
counter. A missing counter yields a blank cell.
"""
import argparse
import csv
import ctypes as c
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

import numpy as np

from study_trace import capture, read_json, require


class Value(c.Structure):
    _fields_ = [("status", c.c_uint32), ("count", c.c_int64)]


class Entry(c.Structure):
    _fields_ = [("name", c.c_wchar_p), ("value", Value)]


class Dedicated:
    def __init__(self):
        self.handle = c.c_void_p()
        self.counter = c.c_void_p()
        if os.name == "nt":
            self.dll = c.WinDLL("pdh")
            self.dll.PdhOpenQueryW(None, 0, c.byref(self.handle))
            if self.handle:
                path = r"\GPU Process Memory(*)\Dedicated Usage"
                self.dll.PdhAddEnglishCounterW(self.handle, path, 0, c.byref(self.counter))

    def sample(self, pid):
        if not self.counter or self.dll.PdhCollectQueryData(self.handle):
            return None
        size, count = c.c_uint32(), c.c_uint32()
        args = [self.counter, 0x400, c.byref(size), c.byref(count)]  # PDH_FMT_LARGE
        read = self.dll.PdhGetFormattedCounterArrayW
        read(*args, None)
        if not 0 < size.value < 8*1024*1024:
            return None
        buf = c.create_string_buffer(size.value)
        if read(*args, buf) or count.value*c.sizeof(Entry) > len(buf):
            return None
        entries = c.cast(buf, c.POINTER(Entry))
        selected = [e.value.count for e in entries[:count.value]
                    if e.value.status in (0, 1) and e.name.startswith("pid_{}_".format(pid))]
        return sum(selected) if selected else None

    def close(self):
        if self.handle:
            self.dll.PdhCloseQuery(self.handle)


def one(build, job, work, monitor=True, timeout=1800, modules=None, policy=None, baseline=None):
    root = work/"cache/pyrrha"/job.name
    root.mkdir(parents=True)
    shutil.copyfile(job/"job.json", root/"job.json")
    shutil.copytree(job/"input", root/"input")
    runtime = (build/"runtime.txt").read_text(encoding="utf-8-sig").splitlines()
    if modules is not None:
        if not (modules/"uipc_backend_cuda.dll").is_file():
            raise ValueError("Missing isolated backend")
        runtime.insert(0, str(modules))
    if policy is not None:
        if modules is None or policy not in ("trace", "skip", "half", "trace-skip", "trace-half"):
            raise ValueError("Unexpected research mode")
        (work/"prediction.in").write_text(policy, encoding="ascii")
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(runtime+[env["PATH"]])
    args = [build/"Release/PyrrhaCudaWorker.exe", "run", "--job", root/"job.json"]
    meter = Dedicated() if monitor else None
    samples = []
    with (work/"process.txt").open("xb") as log:
        began = time.perf_counter()
        proc = subprocess.Popen(args, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            while proc.poll() is None:
                try:
                    proc.wait(timeout=.1)
                except subprocess.TimeoutExpired:
                    if meter:
                        value = meter.sample(proc.pid)
                        if value is not None:
                            samples.append(value)
                    if time.perf_counter()-began > timeout:
                        raise TimeoutError(job)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if meter:
                meter.close()
    wall = time.perf_counter()-began
    record = dict(wallS=wall, code=proc.returncode, samples=len(samples),
                  dedicatedMiB=max(samples)/2**20 if samples else None)
    if not proc.returncode:
        rows = (root/"worker.log").read_text("utf-8-sig").splitlines()
        [timing] = [json.loads(x[7:]) for x in rows if x.startswith("timing ")]
        require(timing["inputHash"] == read_json(job/"job.json")["inputHash"], "Input identity changed")
        require(read_json(root/"status.json")["phase"] == "complete", "Incomplete Worker")
        record.update({k: timing[k] for k in ("inputHash", "vertices", "device", "newton", "peakNewtonIterations",
                                             "linearIterations", "lineSearchTrials", "velocityPrediction")})
        record.update({k+"S": timing["seconds"][k] for k in ("advance", "solve", "worker", "frameP95", "stepPeak")})
        record["inputBytes"] = sum(f.stat().st_size for f in (root/"input").rglob("*") if f.is_file())
        record["outputBytes"] = sum(f.stat().st_size for f in (root/"output").rglob("*") if f.is_file())
        actual = capture(root)
        if baseline is None:
            reference = capture(job)
        elif baseline == root:
            reference = actual
        else:
            reference = capture(baseline)
        require(actual.job["inputHash"] == reference.job["inputHash"], "Wrong baseline input")
        diff = np.linalg.norm(actual.cloth.astype(float)-reference.cloth, axis=-1)*1000
        record.update(peakDiffMm=float(diff.max()), p95DiffMm=float(np.percentile(diff, 95)))
    with (work/"metrics.json").open("x") as f:
        json.dump(record, f, indent=2, allow_nan=False)
    return record


def rounds(build, jobs, output, monitor=True):
    """A warm-up per case and a balanced cyclic schedule in alternating directions."""
    output.mkdir(parents=True)
    cases = list(jobs)
    order = [0]+[i for pair in zip(range(1, len(cases)), reversed(range(1, len(cases)))) for i in pair]
    order = list(dict.fromkeys(order))
    with (output/"timing.csv").open("x", newline="", encoding="utf-8-sig") as f:
        writer = None
        for k in range(len(cases)+1):
            for pos, idx in enumerate(range(len(cases)) if not k else order):
                name = cases[(idx+max(0, k-1)) % len(cases)]
                rec = one(build, jobs[name], output/("{}-{}".format(name, k)), monitor)
                print(k, name, rec, flush=True)
                if rec["code"]:
                    raise RuntimeError("Worker failed in "+name)
                if writer is None:
                    writer = csv.DictWriter(f, ["round", "position", "case"]+list(rec))
                    writer.writeheader()
                writer.writerow(dict(rec, round=k, position=pos, case=name))
                f.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("build", "jobs", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--no-monitor", action="store_true")
    opt = parser.parse_args()
    rounds(opt.build.resolve(), {k: Path(p).resolve() for k, p in read_json(opt.jobs).items()},
           opt.output.resolve(), not opt.no_monitor)
