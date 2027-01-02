"""Independent thread, compression and fold measurements on the two-panel fixtures."""
import csv
import json
import math
from pathlib import Path

import numpy as np


def load(path):
    return json.loads(path.read_bytes())


def keep(ok, reason):
    if not ok:
        raise ValueError(reason)


def norm(x):
    return np.linalg.norm(x, axis=-1)


def export(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as dest:
        writer = csv.DictWriter(dest, list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)


def peaks(s, z, resolution):
    """Positive maxima at least 0.35 mm above trend, 0.6 mm prominent on both sides."""
    z = z-np.polyval(np.polyfit(s,z,1),s)
    candidates = np.flatnonzero((z[1:-1] >= z[:-2]) & (z[1:-1] > z[2:]) & (z[1:-1] >= .35))+1
    accepted = []
    for i, k in enumerate(candidates):
        left = candidates[i-1] if i else 0
        right = candidates[i+1] if i+1 < len(candidates) else len(z)-1
        if z[k]-max(z[left:k+1].min(), z[k:right+1].min()) >= .6:
            accepted.append(k)
    spacing = np.diff(s[accepted])
    resolved = spacing[spacing >= resolution-1.e-7]
    return dict(rmsMm=float(np.sqrt(np.mean(z*z))), rangeMm=float(np.ptp(z)),
                peaks=len(accepted), unresolved=len(spacing)-len(resolved),
                spacingMm=float(np.median(resolved)) if len(resolved) else None)


def calibrate():
    s = np.linspace(0,180,181)
    rows = []
    for label, height, period, limit, expected in [
            ("flat",0.,45.,24.,0), ("noise",.15,45.,24.,0),
            ("four",1.5,45.,24.,4), ("near",1.2,20.,24.,9)]:
        trace = 5.+.23*s+height*np.sin(2*math.pi*s/period)
        v = peaks(s,trace,limit)
        keep(v["peaks"] == expected, "Wrong fold count in "+label)
        if expected == 4:
            keep(math.isclose(v["spacingMm"],period,abs_tol=1.), "Wrong fold period")
        else:
            keep(v["spacingMm"] is None, "Spurious resolved fold")
        rows.append(dict(case=label,amplitudeMm=height,periodMm=period,minimumMm=limit,**v))
    return rows


def thread_records(scene, preview):
    base = scene["secondVertex"]
    sides = scene["panels"]
    def material(index):
        index = int(index)
        side = int(index >= base)
        return [side]+list(sides[side]["uv"][index-base*side])
    rows = []
    for i, v in enumerate(preview["links"]):
        rows.append(dict(thread=i, point=material(v["p"]), a=material(v["i"]), b=material(v["j"]),
                         **{k:v[k] for k in ("mix","initialMm","stiffness","slackMm","startFrame",
                                             "closeFrames","endFrame","fromB")}))
    return rows


def read(run):
    scene = load(run/"scene.json")
    root = run/"result"
    plan = load(root/"preview.json")
    summary = load(root/"summary.json")
    t = np.fromfile(root/"steps.bin", "<f4").reshape(-1, len(scene["pointsMm"]),3).astype(float)*1000
    keep(len(t) == summary["steps"]+1 == scene["frames"]*scene["substeps"]+1 and np.isfinite(t).all(),
         "Wrong position stream")
    with (root/"steps.csv").open() as f:
        details = list(csv.DictReader(f))
    keep(len(details) == len(t)-1 and all(i == int(r["step"]) for i,r in enumerate(details,1)),
         "Missing accepted step")
    summary.update(gapMinMm=min(float(v["gapMm"]) for v in details),
                   fixedMaxMm=max(float(v["fixedMm"]) for v in details),
                   conflicts=sum(int(v["selfConflicts"]) for v in details))
    keep(summary["gapMinMm"] > 0 and summary["fixedMaxMm"] < .00001 and not summary["conflicts"],
         "Invalid clearance or pin")
    return scene, plan, summary, t


def thread_balance(case, scene, plan, x):
    # Re-evaluate the physical schedule at the recorded float positions.
    # The force is an independent calculation, not an SDK gradient recorder.
    sub = scene["substeps"]
    frames = np.arange(len(x))/sub
    distances, tensions, table = [], [], []
    reaction = np.zeros_like(x)
    flags = np.zeros(len(x), int)
    final = scene["delayFrames"]+abs(scene["zipFrames"])+scene["closeFrames"]
    release = plan["releaseFrame"]
    boundary = release or scene["frames"]-1
    for i, w in enumerate(plan["links"]):
        u, a, b, t = (w[k] for k in ("p","i","j","mix"))
        d = x[:,u]-((1.-t)*x[:,a]+t*x[:,b])
        gap = norm(d)
        keep(np.all(gap > 0.),"Coincident thread ends")
        free = np.full_like(gap,w["slackMm"])
        if scene["closeFrames"]:
            alpha = np.clip((frames-w["startFrame"])/scene["closeFrames"],0.,1.)
            free += max(0.,gap[0]-w["slackMm"])*(1-alpha)**2*(1+2*alpha)
        on = (frames > w["startFrame"]) & ((release == 0) | (frames <= release))
        force = on*np.maximum(0., gap-free)*.001*w["stiffness"]
        point = -force[:,None]*d/gap[:,None]
        reaction[:,u] += point
        reaction[:,a] -= point*(1-t)
        reaction[:,b] -= point*t
        flags += on.astype(int)
        distances.append(gap)
        tensions.append(force)
        table.append(dict(case=case,thread=i,**w,mark=[u,a] in scene["marks"] and a == b,
                          firstActiveStep=int(np.flatnonzero(on)[0]),
                          finalCloseMm=gap[final*sub], lastHeldMm=gap[boundary*sub],
                          lastHeldN=force[boundary*sub], nextStepMm=gap[boundary*sub+1],
                          nextStepN=force[boundary*sub+1], lastFrameMm=gap[-1]))
    if release:
        keep(not np.any(flags[release*sub+1:]) and flags[release*sub] == len(table), "Early or late release")
    residual = norm(reaction.sum(axis=1))
    torque = norm(np.cross(x*.001, reaction).sum(axis=1))
    return table, np.transpose(distances), np.transpose(tensions), residual, torque, flags


def normals(x, faces):
    a, b, c = (x[:,faces[:,k]] for k in range(3))
    raw = np.cross(b-a,c-a)
    mag = norm(raw)
    return raw/mag[:,:,None], mag


def line_shape(side, points, line):
    # Include new row midpoints. All parameter distances are measured on
    # the undeformed material strip and uniformly resampled only for metrics.
    uv = np.asarray(side["uv"])
    vertices = np.flatnonzero(uv[:,0] == line)
    vertices = vertices[np.argsort(uv[vertices,1])]
    end = uv[vertices[-1],1]
    coord = np.linspace(0.,end,421)
    base = points[:side["baseSize"]].reshape(-1,side["n"]+1,3)
    u = (base[-1]-base[0]).mean(axis=0)
    v = (base[:,-1]-base[:,0]).mean(axis=0)
    n = np.cross(u,v)
    keep(norm(n) > .001,"Collapsed chart")
    n /= norm(n)
    if n[2] < 0:
        n *= -1
    height = points[vertices]@n
    z = np.interp(coord,uv[vertices,1],height)
    # Nyquist guard uses the original boundary interval even if the inner
    # material line has more midpoint samples.
    return dict(**peaks(coord,z,2*end/side["n"]),
                tiltDeg=math.degrees(math.acos(float(np.clip(n[2],0,1)))))


def from_reference(scene, x, dense):
    # New vertices of the numerical reference that are absent in a candidate
    # are sampled on the undeformed parent edge, never by proximity.
    blocks = []
    for row, target, offset in zip(scene["panels"], dense["panels"], [0,scene["secondVertex"]]):
        n = row["baseSize"]
        keep(n == target["baseSize"] and row["uv"][:n] == target["uv"][:n], "Mismatched material charts")
        pairs = {tuple(e):n+i for i,e in enumerate(row["mid"])}
        keep(set(pairs).issubset({tuple(e) for e in target["mid"]}), "Missing reference edge")
        def sample(e):
            if tuple(e) in pairs:
                return x[:,offset+pairs[tuple(e)]]
            return .5*(x[:,offset+e[0]]+x[:,offset+e[1]])
        result = np.concatenate([x[:,offset:offset+n],np.stack([sample(e) for e in target["mid"]],axis=1)],axis=1)
        blocks.append(result)
    return np.concatenate(blocks,axis=1)


def assess(case, bundle, reference=None):
    scene, plan, summary, x = bundle
    sub = scene["substeps"]
    table, gap, tension, imbalance, moment, active = thread_balance(case,scene,plan,x)
    base = scene["secondVertex"]
    na, nb = (side["n"] for side in scene["panels"])
    a, b = x[:,:na+1], x[:,base:base+nb+1]
    arc = lambda y: norm(np.diff(y,axis=1)).sum(axis=1)
    la, lb = arc(a), arc(b)
    spanA, spanB = norm(a[:,0]-a[:,-1]), norm(b[:,0]-b[:,-1])
    n, area = normals(x,np.asarray(scene["triangles"]).reshape(-1,3))
    turns = (np.einsum("tij,tij->ti", n[1:], n[:-1]) <= 0.)
    summary.update(case=case, threads=len(table), release=plan["releaseFrame"],
                   nodes=x.shape[1], minAltitudeMm=min(t["minimumMm"] for t in scene["panels"]),
                   minAreaRatio=(area/area[0]).min(), stepTurns=int(turns.sum()),
                   imbalanceN=imbalance.max(), momentNm=moment.max(), peakTensionN=tension.max())
    last = (plan["releaseFrame"] or scene["frames"])*sub
    close = (scene["delayFrames"]+scene["closeFrames"]+abs(scene["zipFrames"]))*sub
    window = slice(close,last+1)
    summary.update(spanA=spanA[last],spanB=spanB[last],arcA=la[last],arcB=lb[last],
                   takeUpMm=la[last]-spanA[last],stretchBPercent=100*(lb[last]/lb[0]-1),
                   gapHeldMaxMm=gap[window].max(),gapLastMaxMm=gap[last].max(),
                   gapLastMeanMm=gap[last].mean(), afterGapMm=gap[-1].max())
    if last+1 < len(x):
        summary["afterReleaseN"] = tension[last+1:].max()
    if reference:
        other, _, _, dense = reference
        q = from_reference(scene,x[::sub],other)
        keep(q.shape == dense[::sub].shape and np.max(norm(q[0]-dense[0])) < 2.e-5, "Wrong F0 match")
        delta = norm(q-dense[::sub])
        held = delta[close//sub:last//sub+1]
        after = delta[last//sub+1:]
        # Material outline consists of both outer rails and both free ends.
        border, strip = [], []
        for d in other["panels"]:
            uv = np.asarray(d["uv"])
            border.extend((uv[:,0] == 60) | (uv[:,1] == 0) | (uv[:,1] == uv[:,1].max()))
            strip.extend(uv[:,0] <= 12.)
        summary.update(holdP95Mm=np.percentile(held,95), holdMaxMm=held.max(),
                       afterP95Mm=np.percentile(after,95), afterMaxMm=after.max(),
                       contourP95Mm=np.percentile(after[:,border],95), nearP95Mm=np.percentile(held[:,strip],95))
    time = []
    for k in range(0,len(x),sub):
        r = dict(case=case,frame=k//sub,active=active[k],totalN=tension[k].sum(),maxGapMm=gap[k].max(),
                 arcA=la[k],arcB=lb[k],spanA=spanA[k],spanB=spanB[k])
        for side,offset,tag in zip(scene["panels"], [0,base], ["A","B"]):
            for width in [0,12]:
                values = line_shape(side,x[k,offset:],width)
                for key,v in values.items():
                    r[tag+str(width)+key] = v
        time.append(r)
    summary.update({k:v for k,v in time[last//sub].items() if k.startswith(("A","B"))})
    return summary, table, time

def check_panel(run, bundle):
    """Measure whether each of the two mirrored jobs added a force.

    On the free A panel, internal forces cancel. Only compare steps with
    both previous and accepted positions outside the inter-panel IPC band.
    """
    scene, preview, summary, x = bundle
    _, _, tension, _, _, _ = thread_balance(run.name,scene,preview,x)
    with (run/"result/steps.csv").open() as f:
        margins = np.r_[10.,[float(q["gapMm"]) for q in csv.DictReader(f)]]
    sub = scene["substeps"]
    base = scene["secondVertex"]
    keep(not any(i < base for i in scene["fixed"]), "Fixed A invalidates momentum audit")
    faces = np.asarray(scene["triangles"]).reshape(-1,3)
    faces = faces[faces[:, 0] < base]
    xyz = x[:,:base]*.001
    a,b,c = xyz[0,faces].transpose(1,0,2)
    lump = .2*norm(np.cross(b-a,c-a))/6.
    mass = np.bincount(faces.ravel(),np.repeat(lump,3),minlength=base)
    dx = np.diff(xyz,axis=0,prepend=xyz[:1])
    acc = np.diff(dx,axis=0,prepend=dx[:1])*(30*sub)**2
    force = np.einsum("tij,i->tj",acc,mass)
    target = np.zeros_like(force)
    for i,link in enumerate(preview["links"]):
        t = link["mix"]
        v = x[:,link["p"]]-(1-t)*x[:,link["i"]]-t*x[:,link["j"]]
        sign = 1. if link["fromB"] else -1.
        target += (sign*tension[:,i]/norm(v))[:,None]*v
    separated = np.r_[False,(margins[1:] > .501) & (margins[:-1] > .501)]
    mask = separated & (norm(target) > 1.e-5)
    keep(mask.any(), "No isolated step with nonzero thread tension")
    fit = float((target[mask]*force[mask]).sum() / np.square(target[mask]).sum())
    rms = lambda x: float(np.sqrt(np.mean(norm(x)**2)))
    first = (preview["releaseFrame"] or scene["frames"])*sub+1
    post = separated & (np.arange(len(x)) >= first)
    return dict(case=run.name, samples=int(mask.sum()), scale=fit, onceRmsN=rms((force-target)[mask]),
                twiceRmsN=rms((force-2*target)[mask]), afterSteps=int(post.sum()),
                afterPeakN=float(norm(force[post]).max()) if post.any() else None)
