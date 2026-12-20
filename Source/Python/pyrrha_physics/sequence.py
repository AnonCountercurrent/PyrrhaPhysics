"""Incremental exports from a mounted cloth or a single wrap in Maya."""
import json

from maya import cmds

from ._incremental import Sampling


def options(node, start=None, end=None, space="world", include_bind_pose=False,
            uv_set=None, allow_unchecked=False):
    args = {"node": node, "space": space}
    for name, value in (("startFrame", start), ("endFrame", end)):
        if value is not None:
            if type(value) is not int:
                raise ValueError("Use integer sequence frames.")
            args[name] = value
    if uv_set is not None:
        args["uvSet"] = uv_set
    if include_bind_pose:
        args["includeBindPose"] = True
    if allow_unchecked:
        args["allowUnchecked"] = True
    return args


def preview(node, **settings):
    return json.loads(cmds.pyrExportSequence(checkOnly=True, **options(node, **settings)))


class Export(Sampling):
    def __init__(self, node, **settings):
        super().__init__(cmds.pyrExportSequence, options(node, **settings))


def export(node, **settings):
    """Synchronous helper for standalone use. UI controllers should step on idle."""
    job = Export(node, **settings)
    try:
        count = job.begin()["sampleCount"]
        for _ in range(count):
            job.step()
        return job.finish()
    finally:
        job.cancel()
