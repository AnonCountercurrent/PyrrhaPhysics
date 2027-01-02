"""Two material panels with locked boundary chains for landmark and density studies."""
import argparse
from collections import Counter
import itertools
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

# The reference garment refiner has no Maya runtime dependency.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"Maya"))
import graded


MIN_HEIGHT_MM = 2.1
LAYERS = 5
WIDTH = 60.
NAMES = ("base", "A", "B", "split", "scatter", "dense")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def panel(n, length, sign, warp, profile=None):
    points, uv, faces = [], [], []
    lengths = np.full(n, length/n) if profile is None else np.asarray(profile)
    check(lengths.shape == (n,) and np.isclose(sum(lengths), length), "Invalid edge profile")
    y = np.r_[0., np.cumsum(lengths)]
    for j in range(LAYERS+1):
        for i in range(n+1):
            u, v = j/LAYERS, y[i]/length
            # The seam stays straight. Seed a tiny out-of-plane imperfection
            # away from it so the long side can buckle without a random kick.
            seed = math.sin(5*math.pi*v)+.35*math.sin(8*math.pi*v+.42)
            z = warp*math.sin(math.pi*u)*seed if 0 < j < LAYERS else 0.
            points.append((sign*(7.5+WIDTH*u), y[i]-length/2., z))
            uv.append((WIDTH*u, y[i]))
            if i and j:
                d = j*(n+1)+i
                a, b, c = d-n-2, d-n-1, d-1
                cells = [(a, c, d), (a, d, b)] if (i+j)%2 else [(a, c, b), (c, d, b)]
                faces.extend(cells if sign > 0 else [t[::-1] for t in cells])
    return dict(x=points, uv=uv, f=faces, n=n, length=length)


def candidates(p):
    occurrences = Counter(e for f in p["f"] for e in graded.edges(f))
    check(max(occurrences.values()) == 2, "Nonmanifold panel")
    uv = np.asarray(p["uv"])
    protected = {(k, k+1) for k in range(p["n"])}
    check(all(occurrences[e] == 1 for e in protected), "Broken open boundary")
    return sorted(((float(uv[i, 0]+uv[j, 0])/2, (i, j))
                   for i, j in occurrences if (i, j) not in protected),
                  key=lambda row: (row[0], ((row[1][0]+row[1][1])*2654435761) % 2**32, row[1]))


def choices(panels, name, budget):
    ea, eb = [candidates(p) for p in panels]
    if name == "base":
        return [[], []]
    if name == "dense":
        return [ea, eb]
    check(0 < budget <= min(len(ea), len(eb)) and budget % 2 == 0, "Unequal refinement budget")
    if name == "A":
        return [ea[:budget], []]
    if name == "B":
        return [[], eb[:budget]]
    if name == "split":
        return [ea[:budget//2], eb[:budget//2]]
    check(name == "scatter", "Unknown density method")
    # Greedy, deterministic coverage in the two unfolded charts.
    centers = []
    for side, (p, table) in enumerate(zip(panels, [ea, eb])):
        for index, (d, e) in enumerate(table):
            u, v = np.asarray(p["uv"])[list(e)].mean(axis=0)
            centers.append(((u+7.5)*(2*side-1), v-p["length"]/2, side, index))
    xy = np.array(centers)[:, :2]
    dist = np.sum(xy*xy, axis=1)
    output = [[], []]
    for j in range(budget):
        pick = int(dist.argmax())
        _, _, side, index = centers[pick]
        output[side].append([ea, eb][side][index])
        near = np.sum((xy-xy[pick])**2, axis=1)
        dist = np.minimum(dist, near) if j else near
    return output


def refined(panel, table):
    active = {edge for _, edge in table}
    base = panel["x"]
    for f in panel["f"]:
        check(graded.altitude([base[i] for i in f]) >= MIN_HEIGHT_MM, "Small base triangle")
    while True:
        remove = set()
        patterns = []
        for face in panel["f"]:
            local = graded.local_positions([base[i] for i in face])
            edges = graded.edges(face)
            mask = [e in active for e in edges]
            pattern = graded.children(mask, local)
            if any(graded.altitude([local[i] for i in t]) < MIN_HEIGHT_MM for t in pattern):
                remove.update(e for e in edges if e in active)
            patterns.append(pattern)
        if not remove:
            break
        active -= remove
    midpoints = sorted(active)
    ids = {e: len(base)+k for k,e in enumerate(midpoints)}
    faces = []
    for face, pattern in zip(panel["f"], patterns):
        local = list(face)+[ids.get(e) for e in graded.edges(face)]
        faces.extend(tuple(local[v] for v in t) for t in pattern)
    def extend(vals):
        return vals+[tuple((a+b)*.5 for a,b in zip(vals[i], vals[j])) for i,j in midpoints]
    points = extend(base)
    edges = Counter(e for f in faces for e in graded.edges(f))
    original = Counter(e for f in panel["f"] for e in graded.edges(f))
    for e, v in ids.items():
        check(e not in edges and all(edges[tuple(sorted((i,v)))] == original[e] for i in e), "Hanging point")
    check(all(edges[(k,k+1)] == 1 for k in range(panel["n"])), "Seam edge was split")
    check(len(set(itertools.chain.from_iterable(faces))) == len(points), "Unused vertex")
    minimum = min(graded.altitude([points[i] for i in f]) for f in faces)
    check(minimum >= MIN_HEIGHT_MM, "Failed to protect minimum altitude")
    return dict(points=points, uv=extend(panel["uv"]), faces=faces, mid=midpoints,
                n=panel["n"], baseSize=len(base), minimumMm=minimum, removed=len(table)-len(active),
                widthMm=max([0.]+[d for d,e in table if e in active]))


def fixture(name="base", length=210., mirror=False, bend=1.e-5, zipper=0, fine=1, kind="simple",
            joint=False, swap=False, reverse=False, hold=9, sub=6):
    sign = 1 if mirror else -1
    na, nb = 14*fine, 7*fine
    marks = []
    profile = None
    if kind in ("quarter", "uniform"):
        na, nb = 8, 4
        length = 175.
        if kind == "quarter":
            marks = [(2, 2)]
    elif kind == "mixed":
        length = 175.
        # Equal totals, opposite signs of the imposed mismatch on each half.
        na = nb = 14
        profile = [15.]*7+[10.]*7
        marks = [(7, 7)]
    elif kind != "simple":
        raise ValueError("Unknown fixture")
    panels = [panel(na, length, sign, .28, profile),
              panel(nb, 175., -sign, 0., profile[::-1] if profile is not None else None)]
    budget = 44 if fine == 1 else 86
    selected = choices(panels, name, budget)
    a, b = [refined(p, t) for p,t in zip(panels, selected)]
    if name not in ("base", "dense"):
        check(sum(len(t["mid"]) for t in (a,b)) == budget, "Unequal attainable budgets")
    offset = len(a["points"])
    seam = list(range(offset, offset+nb+1))
    # The four short-panel corners pin the span and its back edge.
    pins = [offset, offset+nb, offset+LAYERS*(nb+1), offset+LAYERS*(nb+1)+nb]
    return dict(schema="study.seam.1", pointsMm=a["points"]+b["points"], secondVertex=offset,
                triangles=[v for f in a["faces"] for v in f]+[v+offset for f in b["faces"] for v in f],
                a=list(range(na+1)), b=seam[::-1] if reverse else seam, fixed=pins,
                bOrder="reverse" if reverse else "forward", marks=[[i,offset+j] for i,j in marks],
                delayFrames=4, closeFrames=10, holdFrames=hold, zipFrames=zipper, stiffness=100.,
                slackMm=0., bending=bend, substeps=sub, frames=4+10+abs(zipper)+max(hold, 9)+12,
                joint=joint, swapSubmission=swap, kind=kind, mirror=mirror, method=name,
                panels=[{k:v for k,v in t.items() if k not in ("points","faces")} for t in [a,b]])


class ProbeFailure(ValueError):
    """A completed child process returned an unexpected exit status."""


def run(build, scene, root, solve=True, failure=False, trace_modules=None):
    if trace_modules is not None:
        trace_modules = Path(trace_modules).resolve()
        if not solve or not (trace_modules/"uipc_backend_cuda.dll").is_file():
            raise ValueError("Line search tracing requires a solve and a prediction overlay")
    root.mkdir(parents=True)
    with (root/"scene.json").open("x", encoding="utf8") as f:
        json.dump(scene, f, allow_nan=False, ensure_ascii=False)
    runtime = (build/"runtime.txt").read_text("utf-8-sig").splitlines()
    if trace_modules is not None:
        # Read-only line search logging, including a failed step. No restart policy.
        runtime.insert(0, str(trace_modules))
        (root/"prediction.in").write_text("trace", encoding="ascii")
    args = [build/"Release/PyrrhaSeamStudy.exe", root/"scene.json", root/"result"]
    if solve:
        args.append(runtime[0])
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(runtime+[env["PATH"]])
    with (root/"probe.log").open("xb") as log:
        p = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, env=env, cwd=root,
                           timeout=600, creationflags=subprocess.CREATE_NO_WINDOW)
    log = (root/"probe.log").read_text(errors="replace")
    if trace_modules is not None and not (root/"trials.csv").is_file():
        raise ProbeFailure("Line search trace missing in {}. {}".format(root.name, log[-1000:]))
    if bool(p.returncode) != failure:
        raise ProbeFailure("Unexpected result in {}. {}".format(root.name, log[-1000:]))
    if failure:
        return log.strip()
    return json.loads((root/"result/preview.json").read_bytes())


def landmarks():
    for z in [16,-16,0]:
        yield "mark"+str(z), fixture(kind="quarter", zipper=z)
    yield "plain", fixture(kind="uniform", zipper=16)
    yield "joint", fixture(kind="quarter", zipper=16, joint=True)
    yield "swapped", fixture(kind="quarter", zipper=16, joint=True, swap=True, reverse=True)
    yield "forever", fixture(kind="quarter", zipper=16, hold=0)
    yield "mixed", fixture(kind="mixed", zipper=16, joint=True)
    for sub in (12, 24):
        for z in (16, -16):
            yield f"mark{z}x{sub}", fixture(kind="quarter", zipper=z, sub=sub)


def matrix(fine=1):
    for length in [175.,210.]:
        for mirror in [False, True]:
            for zipper, bend in [(0, 1.e-5), (0, 2.e-5), (16, 1.e-5), (16, 2.e-5)]:
                for name in NAMES:
                    tag = "{}-{}-{}-{}-{}".format(int(length), int(mirror), zipper, round(bend*1.e5), name)
                    yield tag, fixture(name, length, mirror, bend, zipper, fine)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("build", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("suite", choices=["landmarks", "density", "fine"])
    p.add_argument("--geometry", action="store_true")
    p.add_argument("--trace-modules", type=Path, help="Write trial energies using a prediction overlay")
    p.add_argument("--kappa", type=float, help="Override requested contact resistance")
    p.add_argument("--substeps", type=int, help="Override the time grid of a density study")
    p.add_argument("--case", action="append", help="Run a specific case name, may be repeated")
    p.add_argument("--keep-going", action="store_true", help="Run remaining cases after a solver failure")
    args = p.parse_args()
    if args.geometry and args.trace_modules is not None:
        p.error("Line search tracing needs a simulation")
    if args.kappa is not None and not (math.isfinite(args.kappa) and args.kappa > 0):
        p.error("Expected a finite, positive resistance")
    if args.substeps is not None and (args.suite == "landmarks" or args.substeps <= 0):
        p.error("Specify positive substeps for density or fine")
    scenes = landmarks() if args.suite == "landmarks" else matrix(2 if args.suite == "fine" else 1)
    failures = []
    missing = set(args.case or [])
    for key, doc in scenes:
        if args.case and key not in missing:
            continue
        missing.discard(key)
        if args.kappa is not None:
            doc["resistance"] = args.kappa
        if args.substeps is not None:
            doc["substeps"] = args.substeps
        try:
            result = run(args.build.resolve(), doc, args.folder.resolve()/key, not args.geometry,
                         trace_modules=args.trace_modules)
        except ProbeFailure as exc:
            if not args.keep_going:
                raise
            failures.append(key)
            print(exc, file=sys.stderr, flush=True)
            continue
        print(key, len(result["links"]), result["releaseFrame"], flush=True)
    if missing:
        p.error("Unknown cases: "+", ".join(sorted(missing)))
    if failures:
        raise SystemExit("Solver failures: "+", ".join(failures))
