"""Independent material-space comparison on actual Maya face-corner bases."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from filter_study import check_padding
from pose_decode import angle, recover, stats
from sleeve_catalog import require
from sleeve_decode import axes, summarize
from sleeve_fields import Field
from sleeve_kinematics import checked, distances
from sleeve_mix import png
from sleeve_rotation import decode, unit
from sleeve_selection import write
from sleeve_target import load_pair, sha, validate_frame, validate_mix
from sleeve_training import snapshot


def read_basis(path, stamp, pair_digest, rows, s):
    doc = json.loads(checked(path, stamp))
    layout = s.lf.astype("<u4").tobytes()+s.uv_ids.astype("<u4").tobytes()+s.uv.astype("<f4").tobytes()
    require(doc["version"] == 1 and doc["pairSha256"] == pair_digest and
            doc["stack"] == ["projected", "skin"] and doc["space"] == "world-m" and
            doc["order"] == ["points-f64", "normal-f32", "tangent-f32", "bitangent-f32"] and
            doc["layout"] == sha(layout) and len(doc["records"]) == len(rows), "Wrong basis provenance")
    result = {}
    for v, row in zip(doc["records"], rows):
        require(v["name"] == row["name"] and v["frame"] == row["frame"] and
                v["file"] == "basis-%04d.bin" % row["frame"] and
                v["pointSha256"] == row["geometry"]["pointSha256"] and
                max(v["errorMm"].values()) < .001, "Wrong basis frame")
        data = checked(path.parent/v["file"], v["sha256"])
        size = len(s.low)*24+len(s.lf)*108
        require(len(data) == v["bytes"] == 2*size, "Invalid basis byte count")
        reconstructed = []
        for offset in (0, size):
            p = np.frombuffer(data, "<f8", 3*len(s.low), offset=offset).reshape(-1, 3)
            a = np.frombuffer(data, "<f4", 27*len(s.lf), offset=offset+len(s.low)*24)
            n, t, b = a.reshape(3, -1, 3, 3)
            basis = np.stack((unit(t), unit(b), unit(n)), axis=2)
            require(np.isfinite(p).all() and np.all(np.abs(np.linalg.det(basis)) > .5),
                    "Invalid Maya points or axes")
            reconstructed.append((p, basis))
        result[row["name"]] = reconstructed
    return result


def basis_errors(s, pair):
    _, _, items, frame = axes(s, s.meta["frames"][0])
    p, actual = pair
    err = distances(p[s.lf], items)
    degrees = angle(frame.reshape(-1, 3), actual.reshape(-1, 3))
    require(err.max() < .001, "Training receiver vertices changed")
    require(degrees.max() < .1, "Unexpected difference in the Maya basis")
    return dict(pointsMm=stats(err), cornerDegrees=stats(degrees))


def images(field, textures, row):
    h, w = field.valid.shape
    normal = png(textures, row["normal"], w, h)
    risk = png(textures, row["risk"], w, h)
    require(np.array_equal(risk[:, :, 0], field.valid*255) and not risk[~field.valid].any()
            and np.array_equal(risk[:, :, 1], (field.valid & (normal[:, :, 2] < 32768))*255)
            and np.count_nonzero(risk[:, :, 1]) == row["nonPositiveZ"]
            and np.count_nonzero(risk[:, :, 2]) == row["beyondHalfTurn"] == 0,
            "Coverage, magnitude or risk channels changed")
    plain = normal.copy()
    plain[~field.valid] = [32768, 32768, 65535]
    pads = check_padding(plain, normal, field.valid, field.s.meta["texture"]["padding"])
    require(pads == 62300, "Wrong padding or unlocked chart")
    return normal


def sample_basis(pair, faces, lo, weights):
    points, frame = pair
    pos = np.einsum("ij,ijk->ik", weights, points[faces[lo]])
    axes = np.einsum("ij,ijkl->ikl", weights, frame[lo])
    det = np.linalg.det(axes)
    require(np.isfinite(det).all() and np.all(np.abs(det) > 1.e-6), "Degenerate receiver frame")
    return pos, axes, det


def compare_frame(field, samples, mixed, truth=None):
    """Truth is optional. With no high reference this only checks algebra and coverage."""
    s = field.s
    actual, skin = samples
    require(mixed.shape == field.images[0].shape, "Unexpected image size")
    values, masks = {}, {}
    seen = np.zeros(len(s.hf), bool)
    trunk = np.array([side == 0 for side, _, _ in field.pattern.tags])[s.lf]
    if truth is not None:
        require(truth.meta["layoutSha256"] == s.meta["layoutSha256"], "Different truth layout")
        points, normals, _, _ = axes(truth, truth.meta["frames"][0])
    for y, x, lo, b, hi, a in field.chunks():
        seen[hi] = True
        p, m, det = sample_basis(actual, s.lf, lo, b)
        base, original, original_det = sample_basis(skin, s.lf, lo, b)
        require(np.array_equal(np.signbit(det), np.signbit(original_det)), "Handedness changed")
        code = decode(mixed[y, x], field.green)
        world = recover(code, m)
        back = unit(np.einsum("ni,nij->nj", world, np.linalg.inv(m)))
        data = dict(roundTrip=angle(code, back), determinant=abs(det), back=code[:, 2] <= 0)
        if truth is not None:
            n = unit(np.einsum("ij,ijk->ik", a, normals[hi]))
            high = np.einsum("ij,ijk->ik", a, points[hi])
            neutral = recover(decode(field.images[0][y, x], field.green), m)
            data.update(skin=angle(n, original[:, 2]), geometry=angle(n, m[:, 2]),
                        neutral=angle(n, neutral), mixed=angle(n, world),
                        skinMm=distances(base, high), projectedMm=distances(p, high))
        for k, array in data.items():
            values.setdefault(k, []).append(array)
        zone = field.masks(lo, b)
        zone["trunk"] = np.einsum("ij,ij->i", b, trunk[lo]) >= .5
        for k, array in zone.items():
            masks.setdefault(k, []).append(array)
    data = {k: np.concatenate(v) for k, v in values.items()}
    require(seen.all() and len(data["roundTrip"]) == field.count and
            np.max(data["roundTrip"]) < 1.e-7, "Incomplete coverage or non-invertible frame")
    result = {}
    for k, parts in masks.items():
        mask = np.concatenate(parts)
        group = dict(count=int(mask.sum()), back=int(np.count_nonzero(data["back"][mask])),
                     minimumDeterminant=float(np.min(data["determinant"][mask])),
                     maxRoundTrip=float(np.max(data["roundTrip"][mask])))
        if truth is not None:
            for key in ("skin", "geometry", "neutral", "mixed"):
                group[key] = summarize(data[key][mask])
            for key in ("skinMm", "projectedMm"):
                group[key] = stats(data[key][mask])
        result[k] = group
    return dict(sourceFaces=int(seen.sum()), covered=field.count, invalid=0,
                uvFraction=float(field.valid.mean()), regions=result)


def rejection_tests(folder, field, bank, doc, mixed, bases, basis_file, stamp, digest):
    def expect_error(test):
        try:
            test()
        except ValueError:
            return
        raise AssertionError("Invalid basis, order or coefficients accepted")

    row = deepcopy(doc["rows"][0])
    row["geometry"]["pointSha256"] = "0"*64
    expect_error(lambda: validate_frame(folder, field.model, row))
    row = deepcopy(doc["rows"][0])
    row["geometry"]["inputSha256"] = "f"*64
    expect_error(lambda: validate_frame(folder, field.model, row))
    row = deepcopy(doc["rows"][0])
    row["coefficients"][0][0] += .125
    expect_error(lambda: validate_frame(folder, field.model, row))
    changed = deepcopy(mixed)
    changed["request"]["layers"].reverse()
    expect_error(lambda: validate_mix(bank, doc, changed))
    changed = deepcopy(mixed)
    changed["outputs"].reverse()
    expect_error(lambda: validate_mix(bank, doc, changed))
    points, basis = bases["Neutral"][0]
    invalid = basis.copy()
    invalid[0, :, 1] = invalid[0, :, 0]
    expect_error(lambda: sample_basis((points, invalid), field.s.lf, np.array([0]), np.array([[1., 0., 0.]])))
    saved = points.copy()
    saved[[0, 1]] = saved[[1, 0]]
    expect_error(lambda: basis_errors(field.s, (saved, basis)))
    different = copy(field.s)
    different.lf = different.lf.copy()
    different.lf[0] = different.lf[0, ::-1].copy()
    expect_error(lambda: read_basis(basis_file, stamp, digest, doc["rows"], different))
    expect_error(lambda: read_basis(basis_file, "f"*64, digest, doc["rows"], field.s))
    return 9


def run(file, digest, basis, stamp, partial=False):
    start = perf_counter()
    bank, model, doc, mixed, textures = load_pair(file, digest, partial)
    field = Field(bank, model)
    bases = read_basis(basis, stamp, digest, doc["rows"], field.s)
    negative = rejection_tests(file.parent, field, bank, doc, mixed, bases, basis, stamp, digest)
    results = {}
    for row, output in zip(doc["rows"], mixed["outputs"]):
        name = row["name"]
        projected = validate_frame(file.parent, model, row)
        skin, _, _ = model.rig.at(row["angles"])
        samples = bases[name]
        require(distances(samples[0][0], projected).max() < .001 and
                distances(samples[1][0], skin).max() < .001, "Maya evaluated a different receiver")
        truth = None
        reference = {}
        if name in bank.names:
            truth = field.views[bank.names.index(name)]
            raw = snapshot(bank.project, bank.entries[name], bank.common, "source", bank.rig)
            reference = dict(projected=basis_errors(truth, samples[0]), skin=basis_errors(raw, samples[1]))
        normal = images(field, textures, output)
        result = compare_frame(field, samples, normal, truth)
        whole = result["regions"]["whole"]
        result["basis"] = reference
        result["status"] = row["geometry"]["status"]
        result["truth"] = truth is not None
        if truth is not None:
            result["within10"] = whole["mixed"]["p95"] <= 10
            print(name, "skin, projected, neutral, mixed", *(round(whole[k]["p95"], 6) for k in
                  ("skin", "geometry", "neutral", "mixed")), "peak axes",
                  reference["projected"]["cornerDegrees"]["max"], flush=True)
        else:
            print(name, "algebra only", whole, flush=True)
        results[name] = result
    summary = dict(version=1, complete=bank.complete, bankSha256=bank.key, pairSha256=digest,
                   basisSha256=stamp, textureSha256=doc["mixSha256"], seconds=perf_counter()-start,
                   allWithin10=all(results[n]["within10"] for n in bank.names),
                   rejections=negative, tests=results)
    path = basis.parent/("world-"+uuid4().hex[:8]+".json")
    print(path.name, write(path, summary), summary["allWithin10"], round(summary["seconds"], 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("digest")
    parser.add_argument("basis", type=Path)
    parser.add_argument("stamp")
    parser.add_argument("--partial", action="store_true")
    run(**vars(parser.parse_args()))
