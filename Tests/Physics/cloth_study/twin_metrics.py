"""Audit same-local-ID histories and per-garment friction on one rotating face."""
import numpy as np

from anchor_audit import audit, basis
from force_audit import RECORD, effective_resistance, barrier_force, forces, length
from study_trace import capture, require


def check(job, folder, bases, *, anchored):
    replay = capture(job,folder)
    physical = replay.job["physics"]
    require(sorted(bases)==[0,49] and replay.cloth.shape==(337,98,3), "Wrong small fixture")
    require(not physical["fixedWorldVertices"] and not physical.get("stitches"), "Unexpected binding")
    for _,_,_,gain,_ in replay.drives():
        require(not gain.any(), "Driven trajectory")
    support, = physical["colliders"]
    require(support["faceCount"]==1 and support["vertexCount"]==3, "Wrong support")
    feature = folder/"features.bin"
    coefficient = effective_resistance(replay, feature)
    trace = folder.with_name(folder.name+"-log")
    if anchored:
        result, _, totals = audit(replay, folder, trace)
        details = np.loadtxt(trace/"anchor-pairs.csv",delimiter=",",skiprows=1)
        require(result["peakForceErrorN"] < 1.e-11, "History does not follow its material point")
        key = np.zeros((337,98), dtype=int)
        event = details[:,0].astype(int),details[:,2].astype(int)
        np.add.at(key,event,1)
        require(key.max()==1 and not key[306:].any(), "Repeated point or stale support")
        matched = (key[:,:49]*key[:,49:]).sum()
        require(2*matched==len(details), "Did not exercise both layers on the same substeps")
        result.update(simultaneousIds=int(matched), starts=int((details[:,9]==0).sum()),
                      kept=int((details[:,9]==1).sum()))
        friction = np.zeros((337,98,3))
        friction[event] = details[:,17:20]
    else:
        details = []
        _, totals = forces(replay, feature, details)
        result = {}
        friction = np.zeros((337,98,3))
        for group in details:
            ids = group["ids"]
            require(np.all(group["primitive"]==0) and np.all(ids[:,0]<98), "Unexpected primitive")
            np.add.at(friction,(group["step"],ids[:,0]),group["shear"])
    assembled = np.zeros_like(friction)
    # contact-vertices.csv is the startup snapshot only. All accepted
    # steps have a separate last-assembly feature record.
    raw = np.fromfile(feature,RECORD)
    tangents = raw[raw["kind"]==ord("F")]
    require(len(tangents)>0 and not tangents["prim"].any()
            and np.all((tangents["ids"][:,0]>=0) & (tangents["ids"][:,0]<98)),
            "Expected only single-triangle point contacts")
    np.add.at(assembled,(tangents["step"],tangents["ids"][:,0]),tangents["f"])
    body = replay.observed[0]
    # The two groups of points remain strictly inside this one triangle.
    _,_,n = basis(body)
    tri = body[:,1:]-body[:,:1]
    offset = replay.cloth-body[:,:1]
    ab = np.linalg.inv(tri@tri.transpose(0,2,1))@tri
    beta = offset@ab.transpose(0,2,1)
    require(beta.min()>0 and beta.sum(axis=2).max()<1., "Point left the supporting face")
    dist = np.einsum("tij,tj->ti",offset,n)
    thickness = .5*physical["material"]["thickness"]+support["radius"]
    pressure = barrier_force(dist,thickness,coefficient)
    result.update(resistance=coefficient,minimumMm=float((dist.min()-thickness)*1000),
                  maxPairImbalanceN=replay.info["peakPairImbalanceN"],
                  residual95N=float(np.percentile(length(totals["residual"][1:-1]),95)))
    masses = replay.areas()*physical["material"]["arealDensity"]
    rows, series, points = [], [], {}
    for label,base in zip(("south","north"),bases):
        mu = support["secondFriction"] if base and "secondFriction" in support else support["friction"]
        idx = slice(base,base+49)
        load = pressure[:,idx].sum(axis=1)
        tangent = friction[:,idx].sum(axis=1)
        m = masses[idx]
        weight = -m.sum()*physical["gravityY"]
        xyz = replay.cloth[:,idx]
        points[label] = xyz
        center = np.einsum("j,tjk->tk",m,xyz)/m.sum()
        offset_mm = (center-center[:1])*1000
        peak = length(friction[:,idx]).max()
        if mu == 0:
            require(peak==0 and not assembled[:,idx].any(), "Frictionless side got a tangent load")
        else:
            require(length(assembled[:,idx].sum(axis=1)).max()>1.e-5, "Missing tangential force record")
        require(load[48:305].min()>0 and not load[305:].any() and not friction[306:,idx].any(),
                "Loss of normal support or delayed detachment")
        # Use the accepted BDF1 momentum change to check each layer separately.
        speed = np.diff(center,axis=0,prepend=center[:1])/replay.dt
        inertia = np.diff(speed,axis=0,prepend=speed[:1])*m.sum()/replay.dt
        err = inertia-tangent-load[:,None]*n
        err[:,1] -= physical["gravityY"]*m.sum()
        # k=305 still uses k=304's lagged normal in its friction trial.
        rows.append(dict(part=label,base=base,mu=mu,weightmN=weight*1000,
                         meanNormalmN=load[48:305].mean()*1000,
                         peakTangentmN=length(tangent).max()*1000,preUpdatePeakmN=length(assembled[:,idx].sum(axis=1)).max()*1000,
                         maxResidualmN=length(err[1:]).max()*1000,p95ResidualmN=np.percentile(length(err[1:]),95)*1000,
                         x14Mm=offset_mm[112,0],x22Mm=offset_mm[176,0],x38Mm=offset_mm[304,0],
                         yFallMm=offset_mm[304,1]-offset_mm[-1,1],
                         normalLast=int(np.flatnonzero(load>0)[-1]),tangentLast=int(np.flatnonzero(length(tangent)>0)[-1])
                         if peak else None))
        for k in range(1,len(center)):
            series.append(dict(step=k,part=label,normalmN=1000*load[k],fxmN=1000*tangent[k,0],
                               fzmN=1000*tangent[k,2],xMm=offset_mm[k,0],yMm=offset_mm[k,1],
                               zMm=offset_mm[k,2],residualmN=length(err[k])*1000))
    if anchored:
        a,b = np.split(friction,2,axis=1)
        both = (length(a)>1.e-7)&(length(b)>1.e-7)
        cos = np.einsum("ij,ij->i",a[both],b[both])/(length(a[both])*length(b[both]))
        result.update(strongPairs=int(both.sum()),opposed=int((cos<-.9).sum()))
        require(result["opposed"]>0,"Opposite motions untested")
    return result, rows, series, points
