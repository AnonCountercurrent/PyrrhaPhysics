"""Explicit, non-gating timing probe for the installed diagnostic backend."""
from pathlib import Path
import ctypes
import json
import os
import random
import statistics
import subprocess
import sys
import time

from maya import cmds
from fixture import height, output, run


class Memory(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong),
                ("peak", ctypes.c_size_t), ("working_set", ctypes.c_size_t),
                ("other", ctypes.c_size_t * 6)]


def peak_mib(handle):
    info = Memory()
    info.cb = ctypes.sizeof(info)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(handle), ctypes.byref(info), info.cb):
        raise ctypes.WinError()
    return info.peak / 1048576


def measure(project):
    import pyrrha_physics
    now = time.perf_counter
    frames = 48
    cmds.file(new=True, force=True)
    cmds.playbackOptions(minTime=1, maxTime=frames)
    cmds.evaluationManager(mode="parallel")
    transform = cmds.polyPlane(sx=399, sy=249, w=39.9, h=24.9, ch=False)[0]
    cmds.polyTriangulate(transform, constructionHistory=False)
    for frame in (1, frames):
        cmds.setKeyframe(transform + ".translateY", time=frame, value=frame,
                         inTangentType="linear", outTangentType="linear")
    cmds.select(transform)
    cmds.pyrCreateCloth()
    info = cmds.pyrValidate()
    assert int(info[1]) == 100000
    result = {"vertices": int(info[1]), "triangles": int(info[2]), "frames": frames,
              "maya": cmds.about(version=True)}
    start = now()
    cmds.pyrCapture(begin="bench")
    for _ in range(frames):
        cmds.pyrCapture(sample=True)
    job = Path(cmds.pyrCapture(finish=True))
    result["capture_including_disk_s"] = now() - start

    # Independent sequential write of the same number of bytes, including flush.
    block = bytes(12 * result["vertices"])
    start = now()
    with (project / "throughput.bin").open("wb") as file:
        for _ in range(frames):
            file.write(block)
        file.flush()
        os.fsync(file.fileno())
    result["sequential_write_fsync_s"] = now() - start

    start = now()
    with subprocess.Popen([str(pyrrha_physics.worker_path()), "run", "--job", str(job)]) as process:
        peak = 0
        while process.poll() is None:
            peak = max(peak, peak_mib(int(process._handle)))
            time.sleep(0.002)
        assert process.returncode == 0
        result["worker_peak_MiB"] = max(peak, peak_mib(int(process._handle)))
    result["worker_s"] = now() - start
    result["position_bytes"] = (job.parent / "output/positions.bin").stat().st_size
    start = now()
    cmds.pyrAttachCache("cache/pyrrha/bench/result.json")
    result["attach_s"] = now() - start
    target = output()
    timings = []
    for frame in random.Random(701).sample(range(1, frames+1), 32):
        start = now()
        actual = height(target, frame, 50000)
        timings.append(1000 * (now() - start))
        assert abs(actual - (frame * 2 - 1)) < 0.0001, (frame, actual)
    result["maya_read_median_ms"] = statistics.median(timings)
    result["maya_read_p95_ms"] = sorted(timings)[30]
    result["mayapy_peak_MiB"] = peak_mib(-1)
    print(json.dumps(result, indent=2))
    if len(sys.argv) == 2:
        with open(sys.argv[1], "x", encoding="utf-8") as report:
            json.dump(result, report, indent=2)


if __name__ == "__main__":
    run(measure)
