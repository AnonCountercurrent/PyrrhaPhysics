"""Pose texture input capture from a mounted physical cloth in Maya."""
from math import isfinite
import json

from maya import cmds

from ._incremental import Sampling


def options(node, frames, target=None, receive_input=False, uv_set=None,
            denominator=None, width=1024, height=1024, bits=16, padding=8,
            deviation_mm=5., invert_green=False):
    """For a cloth pass a target mesh. For a wrap choose its input or output."""
    frames = list(frames)
    if (not frames or any(type(t) is not int or not -(2**31) <= t < 2**31 for t in frames)
            or any(a >= b for a, b in zip(frames, frames[1:]))):
        raise ValueError("Choose unique, increasing integer pose frames.")
    args = dict(node=node, frame=frames)
    for name, value, low, high in (("width", width, 1, 8192), ("height", height, 1, 8192),
                                  ("bits", bits, 8, 16), ("padding", padding, 0, 64),
                                  ("denominator", denominator, 1, 65535)):
        if name == "denominator" and value is None:
            continue
        if type(value) is not int or not low <= value <= high:
            raise ValueError("Invalid pose parameter " + name)
        args[name] = value
    if bits not in (8, 16):
        raise ValueError("Choose RGB8 or RGB16.")
    if type(deviation_mm) not in (int, float) or not isfinite(deviation_mm) or deviation_mm <= 0:
        raise ValueError("Choose a positive deviation threshold in millimetres.")
    args["deviationMm"] = deviation_mm
    for flag, value in (("receiveInput", receive_input), ("invertGreen", invert_green)):
        if type(value) is not bool:
            raise ValueError("Expected a boolean for " + flag)
        if value:
            args[flag] = True
    if target is not None:
        args["target"] = target
    if uv_set is not None:
        args["uvSet"] = uv_set
    return args


def preview(node, frames, **settings):
    """Return the layout and selected settings. The worker checks all poses."""
    return json.loads(cmds.pyrBakePose(checkOnly=True, **options(node, frames, **settings)))


class Capture(Sampling):
    def __init__(self, node, frames, **settings):
        super().__init__(cmds.pyrBakePose, options(node, frames, **settings))


def capture(node, frames, **settings):
    """Synchronous helper for standalone scripts. Step on idle in the UI."""
    job = Capture(node, frames, **settings)
    try:
        for _ in job.begin()["frames"]:
            job.step()
        return job.finish()
    finally:
        job.cancel()
