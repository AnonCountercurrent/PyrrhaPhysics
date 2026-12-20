"""Validate or install one reviewed, independent mesh correction in Maya."""
import json

from maya import cmds


def _call(cloth, target, fit_id, manifest_sha256, **flags):
    if not all(isinstance(s, str) and s for s in (cloth, target, fit_id, manifest_sha256)):
        raise ValueError("Specify the cloth, receiver and complete fit receipt.")
    return json.loads(cmds.pyrPoseFit(cloth=cloth, target=target, fitId=fit_id,
                                      manifestHash=manifest_sha256, **flags))


def inspect(cloth, target, fit_id, manifest_sha256):
    """Check the original animated receiver and captured targets at the current frame."""
    return _call(cloth, target, fit_id, manifest_sha256, checkOnly=True)


def install(cloth, target, fit_id, manifest_sha256):
    """One undoable operation. The caller must choose and approve this receipt."""
    return _call(cloth, target, fit_id, manifest_sha256)


def installed(cloth, target, fit_id, manifest_sha256):
    """Compare the evaluated, corrected receiver against the given static pose."""
    return _call(cloth, target, fit_id, manifest_sha256, installed=True)
