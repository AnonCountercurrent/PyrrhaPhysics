"""Place the collision surfaces before freezing the shared F0."""
import numpy as np
from scipy.spatial import cKDTree
from surface_net import normals, unit, length, dot
from drapery import sculpt, ease, bell
from knit import axis, hemline


def contact_patch(p,n):
    x,y,z = p.T
    mask = ease(y,1370,1410)*ease(n[:,1],.10,.28)
    mask *= ease(y,1600,1575)
    waist = ease(y,1113,1084)*ease(y,1056,1068)
    return np.maximum(mask,waist)


def tailor(base,t):
    x,y,z = base.T
    n = normals(base,t)
    cloth,folds = sculpt(base,n,axis,hemline)
    arm = ease(np.abs(x),153,178)
    # Allow room below the armhole and under the gathers. The smooth body
    # is independent of the folds in the cloth. The upper chest, shoulders
    # and the waist inside the belt enter the activation band.
    pit = bell((np.abs(x)-166)/27)*bell((y-1371)/69)
    shoulder = contact_patch(base,n)
    forearm = ease(y,1210,1120)
    ease_mm = 5.8+1.4*arm+1.2*arm*forearm+3.1*pit
    ease_mm -= 2.0*ease(y,1120,1082)*(1-arm)
    ease_mm -= 1.6*ease(y,1565,1594)
    gap = ease_mm*(1-shoulder)+(1.489-folds)*shoulder
    body = base - gap[:,None]*n
    return cloth,body,shoulder,folds


def fit_proxy(p,t,cloth,faces):
    target,body,mask,folds = tailor(p,t)
    n = normals(p,t)
    use = mask>0
    measured = nearest(body[use],cloth,faces)
    for _ in range(2):
        delta = length(measured-body[use])-1.486
        body[use] += n[use]*((np.minimum(0,delta) + np.maximum(0,delta)*mask[use]**12)[:,None])
        measured = nearest(body[use],cloth,faces)
    # A coarse chord can bridge a valley between two legal sample points.
    # Recess the corresponding patch before freezing either version.
    query = np.arange(len(cloth))
    for _ in range(3):
        closest,face = nearest(cloth[query],body,t,count=14,return_faces=True)
        delta = 1.47-length(cloth[query]-closest)
        bad = delta>.001
        if not np.any(bad):
            break
        push = np.zeros(len(body))
        np.maximum.at(push,t[face[bad]].ravel(),np.repeat(1.08*delta[bad],3))
        body -= push[:,None]*n
        query = query[bad]
    return body


def nearest(sample,p,t,count=24,chunk=6000,return_faces=False):
    """Return the closest point on local triangle candidates for fitting.

    The actual zero-intersection and minimum gap gate in the native solver
    uses a complete triangle hierarchy including edge/edge pairs.
    """
    tree = cKDTree(p[t].mean(axis=1))
    result = np.empty_like(sample)
    face = np.empty(len(sample),int)
    for first in range(0,len(sample),chunk):
        points = sample[first:first+chunk]
        ids = tree.query(points,k=count,workers=4)[1]
        q = np.repeat(points,count,axis=0)
        a,b,c = p[t[ids.ravel()].T]
        normal = unit(np.cross(b-a,c-a))
        projected = q-normal*dot(q-a,normal)[:,None]
        inside = np.ones(len(q),bool)
        best_dist = np.full(len(q),np.inf)
        best_pos = np.empty_like(q)
        for u,v in ((a,b),(b,c),(c,a)):
            e = v-u
            inside &= dot(np.cross(e,q-u),normal)>=0
            part = u + (dot(e,q-u)/dot(e,e)).clip(0,1)[:,None]*e
            distance = dot(q-part,q-part)
            accept = distance<best_dist
            best_pos[accept] = part[accept]
            best_dist[accept] = distance[accept]
        best_pos[inside] = projected[inside]
        which = length(best_pos-q).reshape(-1,count).argmin(axis=1)
        result[first:first+len(points)] = best_pos[np.arange(len(points))*count+which]
        face[first:first+len(points)] = ids[np.arange(len(points)),which]
    return (result,face) if return_faces else result
