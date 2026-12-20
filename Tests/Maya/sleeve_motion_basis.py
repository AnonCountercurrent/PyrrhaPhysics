"""Measure actual Maya motion preview axes and the original skin in the same shot."""
import argparse
from array import array
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from clip_preview_test import error_mm, expected, read_samples, status
from sleeve_basis import checked, require, layout, sample
from wrap import shape


def sha(raw):
    return sha256(raw).hexdigest()


def read(project, path, digest):
    from pyrrha_physics import fit_run
    require(path.parent.parent == project/"data" and path.name == "task.json", "Unexpected project")
    task = json.loads(checked(path, digest))
    evidence = json.loads(checked(project/task["audit"], task["auditSha256"]))
    previous = json.loads(checked(project/evidence["source"], evidence["sha256"]))
    require(not task["short"] and task["facts"] == evidence["facts"] and task["compared"] == 953
            and task["proof"] == previous["proof"] and task["proof"]["verified"]
            and task["proof"]["accepted"], "Reverify the full shot")
    checked(fit_run.executable(), task["workerSha256"])
    source = project/evidence["scene"]
    checked(source, evidence["sceneSha256"])
    folder = project/task["package"]
    ref = task["proof"]
    require(folder == project/"data"/"pyrrha"/"fitClips"/ref["id"], "Wrong clip directory")
    clip = json.loads(checked(folder/"clip.json", ref["manifestSha256"]))
    require(clip["version"] == 2 and clip["id"] == ref["id"] and
            clip["source"] == task["summary"]["source"] and clip["receiver"] == task["summary"]["receiver"]
            and clip["snapshotSha256"] == ref["snapshotSha256"], "Different clip")
    build = json.loads(checked(project/previous["study"], previous["studySha256"]))
    capture = project/build["clip"]
    snap = json.loads(checked(capture, build["clipSha256"]))
    require(snap["snapshot"] == clip["snapshotId"] and snap["sha256"] == ref["snapshotSha256"]
            and snap["scene"] == evidence["scene"] and snap["sceneSha256"] == evidence["sceneSha256"],
            "Different original pose sequence")
    return task, evidence, clip, folder, source, build


def create(task, clip):
    check = cmds.pyrCheckFitClip
    uid = uuid4().hex
    cloth = cmds.ls(clip["source"]["clothId"], type="pyrCloth")
    require(len(cloth) == 1, "Unknown garment")
    try:
        info = json.loads(check(begin=uid, cloth=cloth[0], target=task["facts"]["receiver"],
                                clipId=clip["id"], manifestHash=task["proof"]["manifestSha256"],
                                midpoints=True))
        require(info["total"] == 953, "Wrong trajectory")
        for j in range(info["total"]):
            require(check(sample=uid) == j+1, "Missing substep")
        require(json.loads(check(review=uid)) == task["facts"], "Live shot differs")
        result = json.loads(cmds.pyrPreviewFitClip(audit=uid))
        require(result["id"] == clip["id"], "Wrong installed preview")
        return result
    except Exception:
        check(abort=uid)
        raise


def jump(t):
    oma.MAnimControl.setCurrentTime(om.MTime(t, om.MTime.uiUnit()))
    require(abs(cmds.currentTime(q=True)-t)<1.e-8, "Wrong Maya time")


def cross_check(mesh, raw, frame):
    corners = mesh.getVertices()[1]
    n = 3280*3
    values = array("f")
    values.frombytes(raw[1702*24:])
    error = [0., 0., 0.]
    for k in range(47):
        i = (frame*101+k*209) % n
        v = corners[i]
        m = om.MSpace.kWorld
        direct = (mesh.getFaceVertexNormal(i//3, v, m),
                  mesh.getFaceVertexTangent(i//3, v, m, "map1"),
                  mesh.getFaceVertexBinormal(i//3, v, m, "map1"))
        for j, axis in enumerate(direct):
            actual = om.MVector(values[(n*j+i)*3:(n*j+i+1)*3])
            error[j] = max(error[j], (axis.normal()-actual.normal()).length())
    return error


def run(project, path, digest):
    task, evidence, clip, folder, source, build = read(project, path, digest)
    cmds.file(source.as_posix(), open=True, force=True, prompt=False)
    samples = read_samples(folder)
    require((samples[0], samples[1], len(samples[2])) == (24, 8, 953), "Unexpected samples")
    jump(0)
    skin = evidence["facts"]["receiver"]
    uv = layout(shape(skin))
    started = perf_counter()
    result = create(task, clip)
    status(result, "outside")
    preview = result["shape"]
    require(skin == result["receiver"], "Wrong skin")
    created = perf_counter()
    dest = project/"data"/("sleeve-corners-"+uuid4().hex[:8])
    dest.mkdir()
    records, repeated = [], []
    spec = {}

    def visit(t, check):
        jump(t)
        status(result, "clip")
        err = error_mm(preview, expected(samples, t))
        require(err <= .001, "Unexpected preview geometry")
        raw = bytearray()
        tests = {}
        for name, path in (("preview", preview), ("skin", skin)):
            mesh = shape(path)
            require(layout(mesh) == uv, "Vertex, face or UV order changed")
            block = sample(mesh)
            tests[name] = cross_check(mesh, block, t)
            if check:
                counts, ids = mesh.getNormalIds()
                current = dict(normals=mesh.numNormals, edges=mesh.numEdges,
                               hard=sum(not mesh.isEdgeSmooth(i) for i in range(mesh.numEdges)),
                               assignments=sha(array("I", ids).tobytes()))
                require(spec.setdefault(name,current) == current, "Changing normal assignment")
            raw.extend(block)
        return raw, dict(frame=t, bytes=len(raw), sha256=sha(raw), errorMm=err, cornerChecks=tests)

    for t in range(24, 144):
        block, item = visit(t, True)
        item["file"] = "basis-%04d.bin" % t
        with (dest/item["file"]).open("xb") as fp:
            fp.write(block)
        records.append(item)
    first_pass = perf_counter()
    jump(144)
    status(result, "outside")
    for t in (143, 55, 45, 24, 72, 37, 54, 56, 100, 46, 44):
        block, item = visit(t, False)
        item["identical"] = records[t-24]["sha256"] == item["sha256"]
        if not item["identical"]:
            item["file"] = "seek-%04d.bin" % t
            with (dest/item["file"]).open("xb") as fp:
                fp.write(block)
        repeated.append(item)
    times = dict(audit=created-started, playback=first_pass-created, revisit=perf_counter()-first_pass)
    checked(source, evidence["sceneSha256"])
    doc = dict(version=1, source=path.relative_to(project).as_posix(), sourceSha256=digest,
               maya=cmds.about(version=True), layout=sha(uv), space="world-m", spec=spec, seconds=times,
               stack=["preview","skin"], order=["points-f64","normal-f32","tangent-f32","bitangent-f32"],
               capture=build["clip"], captureSha256=build["clipSha256"], records=records, repeated=repeated)
    report = (json.dumps(doc, indent=2, allow_nan=False)+"\n").encode()
    with (dest/"axes.json").open("xb") as fp:
        fp.write(report)
    print(spec, times, "exact seek", sum(r["identical"] for r in repeated))
    print(dest.name, sha(report))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("digest")
    args = p.parse_args()
    args.path = args.path.resolve()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        root = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        cmds.workspace(root.as_posix(), openWorkspace=True)
        run(root, **vars(args))
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
