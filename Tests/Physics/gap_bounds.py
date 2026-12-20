"""Certify reported closest distances by independent projection bounds, in millimetres."""
import numpy as np

from fold_lines_test import reference


EPSILON = 1.e-6


def dot_rows(a,b):
    return np.einsum("ij,ij->i",a,b)


def unresolved(a,b,axis,bound):
    """One separating projection is sufficient for a lower bound on each pair."""
    n = np.linalg.norm(axis,axis=1)
    u = np.einsum("ijk,ik->ij",a,axis)
    v = np.einsum("ijk,ik->ij",b,axis)
    separation = np.maximum(v.min(axis=1)-u.max(axis=1),u.min(axis=1)-v.max(axis=1))
    return (n<1.e-14)|(separation < bound*n)


def directions(a,b):
    ea = a[:,[1,2,0]]-a
    eb = b[:,[1,2,0]]-b
    yield np.cross(ea[:,0],ea[:,1])
    yield np.cross(eb[:,0],eb[:,1])
    for i in range(3):
        for j in range(3):
            u,v = ea[:,i],eb[:,j]
            diff = a[:,i]-b[:,j]
            yield np.cross(u,v)
            yield diff
            for edge in (u,v):
                yield diff-(dot_rows(diff,edge)/dot_rows(edge,edge))[:,None]*edge


def lower_bound(a,b,axis,span):
    """Prove no surface pair is closer, without using the tree or its distance routines."""
    bound = span-EPSILON
    count = len(a)*len(b)
    x,y = a@axis,b@axis
    if y.min()-x.max()>=bound:
        return dict(pairs=count,local=0)
    lo,hi = b.min(axis=1),b.max(axis=1)
    lower,upper = a.min(axis=1),a.max(axis=1)
    local = 0
    for start in range(0,len(a),96):
        chunk = slice(start,start+96)
        possible = y.min(axis=1)[None,:]-x[chunk].max(axis=1)[:,None]<bound
        for dim in range(3):
            possible &= (lo[:,dim][None,:]-upper[chunk,dim][:,None]<bound)
            possible &= (lower[chunk,dim][:,None]-hi[:,dim][None,:]<bound)
        i,j = np.nonzero(possible)
        if not len(i):
            continue
        local += len(i)
        left = a[i+start]
        right = b[j]
        active = np.arange(len(i))
        for direction in directions(left,right):
            mask = unresolved(left[active],right[active],direction[active],bound)
            active = active[mask]
            if not len(active):
                break
        assert not len(active), (start,i[active][:3],j[active][:3],span)
    return dict(pairs=count,local=local)


def on_face(p,triangle):
    basis = (triangle[1:]-triangle[0]).T
    uv,_,rank,_ = np.linalg.lstsq(basis,p-triangle[0],rcond=None)
    assert rank==2 and min(uv)>-1.e-7 and sum(uv)<1.+1.e-7
    assert np.linalg.norm(p-triangle[0]-basis@uv)<EPSILON


def crossings(origin,z,length,mesh):
    axis = np.eye(3)[np.argmin(abs(z))]
    y = np.cross(z,axis)
    y /= np.linalg.norm(y)
    x = np.cross(y,z)
    local = (mesh[0]-origin)@np.column_stack([x,y,z])
    matches = reference([0.,0.],local,mesh[1])
    return [h for h in matches if -EPSILON<h.z<length+EPSILON]


def largest(hits,faces):
    masks = [frozenset(faces[h["face"]]) for h in hits]
    solutions = {frozenset():0}
    for group in masks:
        for used,total in list(solutions.items()):
            if used.isdisjoint(group):
                combined = used|group
                solutions[combined] = max(total+1,solutions.get(combined,0))
    return max(solutions.values())


def verify(line,cloth,a,b,limits,self_contact):
    x,y = (np.array(line[k])*1000 for k in ("firstM","secondM"))
    length = float(np.linalg.norm(y-x))
    assert abs(length-line["spanMm"])<EPSILON
    left,right = a[0][a[1]],b[0][b[1]]
    assert np.isfinite(length) and length>EPSILON
    on_face(x,left[line["firstFace"]])
    on_face(y,right[line["secondFace"]])
    axis = (y-x)/length
    proof = lower_bound(left,right,axis,length)
    raw = crossings(x,axis,length,cloth)
    hits = line["hits"]
    assert line["state"] in ("empty","measured"),line
    assert bool(hits)==bool(raw)==(line["state"]=="measured")
    for h in raw:
        assert any(abs(item["distanceMm"]-h.z)<EPSILON and item["sign"]==h.sign for item in hits)
    for h in hits:
        assert any(t.face==h["face"] and t.sign==h["sign"] and abs(t.z-h["distanceMm"])<EPSILON for t in raw)
        f = cloth[1][h["face"]]
        assert h["vertices"]==f.tolist()
        p = np.asarray(h["barycentric"])@cloth[0][f]
        assert np.linalg.norm(p-(x+h["distanceMm"]*axis))<EPSILON
    ids = line["selected"]
    assert len(ids)==(largest(hits,cloth[1]) if self_contact else min(1,len(hits)))
    assert len({v for i in ids for v in hits[i]["vertices"]})==3*len(ids)
    if hits:
        d,e,t,eps = limits
        needed = max(d-eps,0.)+max(e-eps,0.)+(len(ids)-1)*max(t-eps,0.)
        assert abs(needed-line["requiredMm"])<EPSILON
        assert abs(length-needed-line["slackMm"])<EPSILON
    else:
        assert line["requiredMm"] is None and line["slackMm"] is None
    return dict(proof,hits=len(hits),independent=len(ids),spanMm=length,slackMm=line["slackMm"])
