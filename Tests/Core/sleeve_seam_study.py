"""Reproduce every threshold crossing of the sleeve's UV cuts at fixed positions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
from time import perf_counter
from uuid import uuid4

import numpy as np

from filter_study import bilinear
from pose_decode import angle, recover, unit
from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_map_delivery import read
from sleeve_map_reopen import source
from sleeve_motion_field import EXTRA, Shot, TIMES
from sleeve_motion_maps import distribution
from sleeve_receiver_study import unpack
from sleeve_seam_field import Footprint, KEYS, Maps, Samples
from sleeve_selection import write


def delivered(data, frame, preview):
    folder, rows, base, records = data
    i = frame-24
    with (base/"receiver.bin").open("rb") as stream:
        stream.seek(i*395092)
        raw = stream.read(395092)
    require(sha256(raw).hexdigest() == records[i]["sha256"] and
            struct.unpack_from("<i", raw)[0] == frame and rows[i]["fileFrame"] == i+1, "Wrong frame")
    actual = unpack(raw[4:])
    require(np.array_equal(actual[0], preview[0]) and
            np.array_equal(actual[1][:, :, 2], preview[1][:, :, 2]), "Mismatched mesh")
    return read(folder, rows[i], "normal"), actual[1]


def jumps(d):
    return angle(d[::2], d[1::2])


def score(f, image, xyz, hn, axes, targets, t):
    pos, high, basis = targets.surface(xyz, hn, axes)
    source_jump = jumps(high)
    require(np.max(source_jump) < 1.e-6, "Hard shading boundary")
    taps = f.rgb(image)
    values = f.blend(taps)
    check = bilinear(image, targets.uv)*(2./65535)-1.
    require(np.max(np.abs(values-check)) < 2.e-14, "Filtering discrepancy")
    normal = recover(values, basis)
    exact = f.normals(hn)
    axes_at_texels = np.einsum("ni,nijk->njk", f.b, axes[f.lo])
    error = angle(recover(taps.reshape(-1, 3), axes_at_texels), exact.reshape(-1, 3))
    require(error.max() < .01, "Incorrect texel-center reconstruction")
    # Counterfactual A filters the exact high normals directly in world space.
    direct = unit(f.blend(exact))
    # Counterfactual B replaces only exterior taps with the neutral tangent color.
    blank = taps.copy()
    blank[f.pad] = [1./65535, 1./65535, 1.]
    unpadded = recover(f.blend(blank), basis)
    jump = jumps(normal)
    err = angle(normal, high)
    diff = angle(normal, direct)
    region = targets.count//2
    measures = dict(jump=jump[:region], endpoints=jump[region:], side=err[:targets.count],
                    world=jumps(direct)[:region], residual=diff[:targets.count],
                    neutral=jumps(unpadded)[:region], texel=error)
    def witness(i):
        idx = np.arange(2*i, 2*i+2)
        k = (idx[:, None]*4+np.arange(4)).ravel()
        loc = np.einsum("ni,nij->nj", f.a[k], xyz[f.hi[k]])
        delta = (loc.reshape(2, 4, 3)-pos[idx, None])*1000
        edge = i if i < region else ((i-region)//2)*28
        grad = angle(exact[idx].reshape(-1, 3), np.repeat(high[idx], 4, axis=0))
        return dict(pair=i, jump=float(jump[i]), worldJump=float(jumps(direct[idx])[0]),
                    edge=targets.cut_edges[2*edge].tolist(), lo=targets.lo[idx].tolist(),
                    high=targets.hi[idx].tolist(), bary=targets.b[idx].tolist(),
                    uv=targets.uv[idx].tolist(), xyz=pos[idx].tolist(), source=high[idx].tolist(),
                    decoded=normal[idx].tolist(), sideError=err[idx].tolist(), residual=diff[idx].tolist(),
                    weights=f.w[idx].tolist(), shift=f.shift[idx].tolist(),
                    xy=np.stack([f.x[idx], f.y[idx]], axis=2).tolist(),
                    xyFrom=np.stack([f.xx[idx], f.yy[idx]], axis=2).tolist(),
                    rgb=image[f.y[idx], f.x[idx]].tolist(), tapMm=np.linalg.norm(delta, axis=2).tolist(),
                    tapDeg=grad.reshape(2, 4).tolist(), tapLo=f.lo[k].reshape(2, 4).tolist(),
                    tapHi=f.hi[k].reshape(2, 4).tolist())
    report = dict(frame=t, sourceMax=float(source_jump.max()),
                  metrics={key:distribution(x) for key,x in measures.items()},
                  worst=witness(int(jump[:region].argmax())),
                  vertex=witness(int(jump[region:].argmax())+region),
                  hits=np.flatnonzero(jump[:region]>10.).tolist())
    if t == 35:
        report["fixed"] = witness(1289)
    return report, measures


def totals(rows, numbers, times):
    selected = [r for r in rows if r["frame"] in times]
    require([r["frame"] for r in selected] == list(times), "Incomplete sequence")
    result = {}
    for key in selected[0]["metrics"]:
        worst = max(selected, key=lambda r:r["metrics"][key]["max"])
        vals = np.concatenate([numbers[t][key] for t in times])
        result[key] = dict(**distribution(vals), frame=worst["frame"],
                           worstP95=max(r["metrics"][key]["p95"] for r in selected))
        if key in ("jump", "endpoints"):
            result[key]["witness"] = worst["worst" if key=="jump" else "vertex"]
    return result


def check_previous(shot, ref, m, report):
    t = report["frame"]
    prev = ref["frames"][t-24]
    require(prev["frame"] == t, "Unexpected reference frame")
    if m.size == 1024:
        a = prev["filtered"]["methods"]["direct"]["seamJump"]
        b = report["metrics"]["jump"]
        require(all(abs(v-b[k]) < 1.e-9 for k,v in a.items()), "Original statistic changed")
    if m.size == 2048 and t in EXTRA:
        old = shot.rows[t-24]["large"]
        require(old["directory"] == "large-"+str(t), "Wrong large map")
        same = checked(shot.base/old["directory"]/"pose.json", old["sha256"])
        current = m.rows[t]["direct"]
        other = checked(m.folder/current["directory"]/"pose.json", current["sha256"])
        require(same == other, "Earlier 2K sample changed")


def summarize(rows, arrays, times):
    return dict(full=totals(rows, arrays, times), common=totals(rows, arrays, KEYS),
                hits={r["frame"]:len(r["hits"]) for r in rows if r["hits"]}, rows=rows)

def study(inputs):
    start = perf_counter()
    shot = Shot(*inputs["baseline"])
    targets = Samples(shot)
    reference = json.loads(checked(*inputs["metrics"]))
    reply = json.loads(checked(*inputs["task"]))["result"]
    data = source(shot.project, reply)
    require(reference["sha256"] == shot.stamp and not reference["trial"] and
            reply["report"]["snapshotSha256"] == shot.info["snapshotSha256"] and
            reply["report"]["clipId"] == shot.info["clip"], "Unexpected reference")
    folder = shot.base.parent/("sleeve-edge-"+uuid4().hex[:8])
    folder.mkdir()
    origin = {key:dict(file=f.resolve().relative_to(shot.project).as_posix(), sha256=sha)
              for key,(f,sha) in inputs.items()}
    results = dict(version=1, inputs=origin, common=KEYS, cuts=106, samplesPerEdge=28,
                   task=reply["batchSha256"], maps={})
    for size, key in ((1024,"baseline"), (512,"small"), (2048,"large"), (4096,"finer")):
        maps = Maps(shot, *inputs[key])
        require(maps.size == size, "Wrong resolution")
        footprint = Footprint(shot, targets, size)
        rows, arrays, verified, other = [], {}, [], {}
        png = 0
        for t in maps.times:
            xyz, hn, preview, _, _ = shot.samples_at(t)
            image = maps.image(t, footprint)
            png += (maps.folder/("direct-"+str(t))/"normal.png").stat().st_size
            report, arrays[t] = score(footprint, image, xyz, hn, preview[1], targets, t)
            rows.append(report)
            check_previous(shot, reference, maps, report)
            if size == 1024:
                real, axes = delivered(data, t, preview)
                r, other[t] = score(footprint, real, xyz, hn, axes, targets, t)
                r["vsStudy"] = float(np.max(np.abs(other[t]["jump"]-arrays[t]["jump"])))
                verified.append(r)
            del image
            if t in KEYS:
                print(size, t, report["metrics"]["jump"]["max"], flush=True)
        entry = summarize(rows, arrays, maps.times)
        entry["mapping"] = dict(**footprint.mapping(), pngBytes=png, frames=len(maps.times),
                                missedHighFaces=maps.doc.get("missedHighFaces", 0),
                                contested=maps.doc.get("contestedPadding", 0))
        results["maps"][str(size)] = entry
        if size == 1024:
            require(entry["full"]["jump"]["above"] == 135 and
                    entry["full"]["jump"]["witness"]["pair"] == 1289, "Known fault changed")
            results["maps"]["delivery"] = summarize(verified, other, TIMES)
    results["seconds"] = perf_counter()-start
    print(folder.name, write(folder/"review.json", results))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    labels = ["baseline", "metrics", "task", "small", "large", "finer"]
    for key in labels:
        p.add_argument(key, type=Path)
        p.add_argument(key+"_sha256")
    args = vars(p.parse_args())
    study({k:(args[k], args[k+"_sha256"]) for k in labels})
