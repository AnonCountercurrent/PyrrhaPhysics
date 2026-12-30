"""Isolated CUDA run for a procedural Maya cloth via the staged worker."""
import json
from pathlib import Path
import subprocess
from time import perf_counter
from uuid import uuid4
from maya import cmds


def capture(cloth, substeps=None, timeout=720, strict=True):
    from pyrrha_physics import runtime, scene
    start = perf_counter()
    if substeps is not None:
        cmds.setAttr(scene.first("pyrSolver")+".substeps", substeps)
    meta = scene.validation_info(cmds.pyrValidate(cloth=cloth, physics=True))
    frames = meta["end"]-meta["start"]+1
    cmds.pyrCapture(cloth=cloth, physics=True, begin=uuid4().hex)
    try:
        while cmds.pyrCapture(sample=True) < frames:
            pass
        path = Path(cmds.pyrCapture(finish=True))
    except Exception:
        cmds.pyrCapture(abort=True)
        raise
    worker, qt = runtime.environment()
    env = {k:qt.value(k) for k in qt.keys()}
    directory = path.parent
    print("Captured", directory.name, meta["vertices"], "vertices", frames, "frames", flush=True)
    submitted = perf_counter()
    with (directory/"engine.log").open("xb") as stream:
        code = subprocess.call([str(worker), "run", "--job", str(path)], cwd=str(worker.parent), env=env,
                               stdout=stream, stderr=subprocess.STDOUT, timeout=timeout,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    status = json.loads((directory/"status.json").read_bytes())
    record = dict(job=directory.name, code=code, status=status,
                  captureSeconds=submitted-start, workerSeconds=perf_counter()-submitted)
    if strict:
        assert not code and status["phase"] == "complete", (record, (directory/"engine.log").read_bytes()[-1400:])
    return directory, record


def mount(path, cloth):
    cmds.pyrAttachCache("cache/pyrrha/{}/result.json".format(path.name), cloth=cloth)
