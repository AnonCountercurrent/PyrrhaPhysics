"""Optional timings and isolated process counters for long Windows integration tests."""
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import time

from benchmark import peak_mib


class Timings:
    def __init__(self, controller, folder, output):
        self.controller = controller
        self.folder = Path(folder)
        self.report = output
        self.handle = self.meter = self.device = None
        self.timestamps = {}
        self.kernel = ctypes.windll.kernel32 if os.name == "nt" else None
        if self.kernel:
            self.kernel.OpenProcess.restype = ctypes.c_void_p

    def __enter__(self):
        tool = shutil.which("nvidia-smi")
        if tool:
            self.device = (self.folder/"device.csv").open("xb")
            self.meter = subprocess.Popen(
                [tool, "--query-gpu=index,memory.used,memory.total", "--format=csv,noheader,nounits",
                 "--loop-ms=250"], stdout=self.device, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.controller.changed.connect(self.sample)
        self.started = time.perf_counter()
        return self

    def sample(self):
        task = self.controller
        phase = task.phase
        self.timestamps.setdefault(phase, time.perf_counter()-self.started)
        if self.kernel and not self.handle and task.process and task.process.processId():
            self.handle = self.kernel.OpenProcess(0x1010, False, int(task.process.processId()))

        if self.handle:
            try:
                peak = peak_mib(self.handle)
                self.report["worker_peak_mib"] = max(peak, self.report.get("worker_peak_mib", 0))
            except OSError:
                pass

    def __exit__(self, exc_type, exc, trace):
        self.controller.changed.disconnect(self.sample)
        total = time.perf_counter()-self.started
        self.report.update(capture_and_solve_seconds=total,
                           capture_seconds=self.timestamps.get("starting"),
                           timestamps=self.timestamps)
        if self.kernel:
            self.report["maya_peak_mib"] = peak_mib(-1)
        if self.handle:
            self.kernel.CloseHandle(ctypes.c_void_p(self.handle))
        if self.meter:
            self.meter.terminate()
            self.meter.wait(timeout=10)
            self.device.close()
            readings = {}
            for line in (self.folder/"device.csv").read_text().splitlines():
                try:
                    index, used, available = map(int,line.split(","))
                except ValueError:
                    continue
                readings.setdefault(index,[]).append(used)
            self.report["shared_device_mib"] = {
                i: dict(samples=len(values), first=values[0], peak=max(values),
                        delta=max(values)-values[0]) for i, values in readings.items()
            }
        if self.controller.directory:
            self.report["bytes"] = sum(path.stat().st_size for path in self.controller.directory.rglob("*")
                                       if path.is_file())
