"""Summarise the moving-plate, finger and seam-crossing research fixtures."""
import numpy as np

from anchor_audit import audit, capture
from force_audit import forces, length
from study_trace import require


def measurements(job, trace, log, tag, variant, delta=.00005):
    """Use the same yield displacement as the solver request, in metres."""
    t = capture(job, trace)
    sub = t.job["physics"]["substeps"]
    require(sub == 8 and t.job["startFrame"] == 0, "Unexpected swatch timeline")
    transitions, events = [], []
    summary = dict(case=tag, variant=variant, inputHash=t.info["inputHash"], newton=t.info["newton"],
                   peakNewton=t.info["peakNewton"], velocityTolerance=t.info["velocityTolerance"])
    if variant == "smooth" or tag == "zero-487":
        b, world = forces(t, trace/"features.bin")
    else:
        numbers, b, world = audit(t, trace, log, moving=variant not in ("frozen", "anchor"),
                                  bridge=variant not in ("anchor", "unlinked"), delta=delta)
        summary.update(numbers)
    if variant != "smooth":
        table = np.loadtxt(log/"accepted-anchors.csv", delimiter=",", skiprows=1, ndmin=2)
        require(np.array_equal(table[:, 0], t.steps[1:]), "Missing commits")
        summary.update(dict(zip(("pt", "ee", "pe", "pp", "snapshots", "selected", "maintained", "moved",
                                 "ambiguous", "sliding", "lost"), map(int, table[:, 1:12].sum(axis=0)))))
        summary["lastSelected"] = int(table[:, 0][table[:, 6] > 0].max(initial=0))
        summary["lastCommit"] = int(table[:, 0][table[:, 12] > 0].max(initial=0))
        if summary["selected"]:
            pairs = np.loadtxt(log/"anchor-pairs.csv", delimiter=",", skiprows=1, ndmin=2)
            prior = np.full((len(table)+1, len(t.observed), t.cloth.shape[1]), -1, dtype=int)
            k, obj, pt = pairs[:, :3].astype(int).T
            prior[k, obj, pt] = np.arange(len(pairs))
            for i in np.where(pairs[:, 9] == 2)[0]:
                before = prior[k[i]-1, obj[i], pt[i]]
                require(before >= 0, "Orphan history")
                f, f0 = pairs[i, 17:], pairs[before, 17:]
                sf, sf0 = f/pairs[i, 10], f0/pairs[before, 10]
                transitions.append(dict(case=tag, variant=variant, step=int(k[i]), body=int(obj[i]),
                                        point=int(pt[i]), beforeN=length(f0), afterN=length(f),
                                        jumpN=length(f-f0), capBeforeN=pairs[before, 10], capAfterN=pairs[i, 10],
                                        normalizedJump=length(sf-sf0), savedM=length(pairs[before, 15:17]),
                                        frozenM=length(pairs[i, 11:13]), motionM=length(pairs[i, 13:15])))
    cloth = t.cloth.mean(axis=1)
    support = np.stack([x.mean(axis=1) for x in t.observed]).mean(axis=0)
    rel = (cloth-support)*1000
    normals = b["normal"].sum(axis=0)
    tangents = b["friction"].sum(axis=0)
    gravity = -world["gravity"][:, 1]
    y = (cloth[:, 1]-cloth[0, 1])*1000
    hold = slice(481, 921)
    over = slice(962, None)
    track = np.stack([length(x-g).max(axis=1) for x, g in zip(t.observed, t.target)]).max(axis=0)
    summary.update(y15=y[120], y30=y[240], y120=y[960], liftMm=y[240]-y[120], dropMm=y[960]-y[992],
                   drift3Mm=rel[240, 1]-rel[960, 1], drift2Mm=rel[480, 1]-rel[960, 1],
                   proxyErrorMm=track.max()*1000, holdProxyMm=track[hold].max()*1000,
                   impulseUNs=length(tangents[961])*t.dt*1.e6,
                   postN=length(normals[over]).max(), postF=length(tangents[over]).max(),
                   residualP95N=np.percentile(length(world["residual"][1:-1]), 95),
                   heldRelResidual=length(world["residual"][hold]).max()/gravity[480],
                   frictionRatio=np.mean(tangents[hold, 1]/gravity[hold]),
                   normalRatio=np.mean(normals[hold, 1]/gravity[hold]),
                   grabRatio=np.mean(world["drive"][hold, 1]/gravity[hold]),
                   capMinMN=b["cap"][:, hold].sum(axis=0).min()*1000,
                   supportCount=int((b["sumNormal"][:, hold].sum(axis=0)>0).sum()))
    tangent = np.array([1., .175, 0.])/np.hypot(1., .175)
    if len(t.observed) == 1:
        travel = (rel-rel[0])@tangent
        summary.update(plateSlipMm=travel[960]-travel[240], earlyMm=travel[240],
                       p95SlipMm=np.percentile(abs(travel[240:961]), 95))
    for i in [1, 2, 120, 240, 241, 244, 245, 246, 247, 248, 249, 250, 304, 305,
              306, 368, 369, 370, 480, 720, 920, 960, 961, 962, 970, 992]:
        rec = dict(case=tag, variant=variant, step=i, yMm=y[i], count=int(b["positive"][:, i].sum()),
                   normalMN=1000*length(normals[i]), fxMN=1000*tangents[i, 0], fyMN=1000*tangents[i, 1],
                   fzMN=1000*tangents[i, 2], supportMN=1000*(normals[i, 1]+tangents[i, 1]),
                   driveMN=1000*world["drive"][i, 1], proxyErrorMm=1000*track[i])
        if variant != "smooth":
            rec.update(assigned=int(table[i-1, 6]), moved=int(table[i-1, 8]), slip=int(table[i-1, 10]),
                       committed=int(table[i-1, 12]), lossJ=table[i-1, 19])
        events.append(rec)
    return summary, transitions, events
