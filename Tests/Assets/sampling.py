"""Improve element aspect ratios on the smooth design, before shaping folds."""
import numpy as np
from surface_net import (length, unit, normals, dot, pairs, improve, project, adjacency, quality)


def collapse(p,t,rim,threshold):
    a = t.ravel()
    b = t[:,[1,2,0]].ravel()
    i,j = np.minimum(a,b), np.maximum(a,b)
    key,count = np.unique(i*len(p)+j,return_counts=True)
    i,j = key//len(p),key%len(p)
    d = length(p[i]-p[j])
    m = (d < threshold) & ((count==1) | (~rim[i] | ~rim[j]))
    order = np.flatnonzero(m)[np.argsort(d[m])]
    if not len(order):
        return p,t,rim
    neighbours = [set() for _ in p]
    for u,v in zip(a,b):
        neighbours[u].add(v)
        neighbours[v].add(u)
    parent = np.arange(len(p))
    taken = set()
    for e in order:
        u,v = i[e],j[e]
        if u in taken or v in taken:
            continue
        if len(neighbours[u]&neighbours[v])!=count[e]:
            continue
        if rim[v] and not rim[u]:
            u,v = v,u
        if rim[u]==rim[v]:
            p[u] = (p[u]+p[v])*.5
        parent[v] = u
        taken.update(neighbours[u])
        taken.update(neighbours[v])
    t = parent[t]
    t = t[(t[:,0]!=t[:,1])&(t[:,1]!=t[:,2])&(t[:,0]!=t[:,2])]
    keep,indices = np.unique(t,return_inverse=True)
    return p[keep],indices.reshape(-1,3),rim[keep]


def split(p,t,rim,threshold):
    i,j,k,l,a,b = pairs(t)
    d = length(p[i]-p[j])
    longest = np.zeros(len(t))
    np.maximum.at(longest,a,d)
    np.maximum.at(longest,b,d)
    m = (d>threshold) & (longest[a]==d) & (longest[b]==d)
    i,j,k,l,a,b = [v[m] for v in (i,j,k,l,a,b)]
    ids = np.arange(len(i))+len(p)
    p = np.row_stack((p,(p[i]+p[j])*.5))
    t[a] = np.column_stack((i,ids,k))
    t[b] = np.column_stack((j,ids,l))
    t = np.row_stack((t,np.column_stack((ids,j,k)),np.column_stack((ids,i,l))))
    return p,t,np.r_[rim,np.zeros(len(i),bool)]


def distribute(p,t,rim,field,spacing,cycles=5):
    for i in range(cycles):
        p,t,rim = collapse(p,t,rim,.78*spacing)
        p,t,rim = split(p,t,rim,1.32*spacing)
        p = project(p,field,rim)
        for _ in range(2):
            improve(p,t,rim)
            avg = adjacency(t,rim)
            p = project(.3*p+.7*(avg@p),field,rim)
    return p,t,rim


def relax(p, t, rim, spacing, field, rounds=80, minimum=.765):
    # Project gradients of the three triangle altitudes onto the local
    # tangent plane. Rims move in their own planes only.
    for step in range(rounds):
        if not step%10:
            if step:
                p = project(p,field,rim)
            improve(p,t,rim)
            i = t.ravel()
            j = t[:,[1,2,0]].ravel()
            k = t[:,[2,0,1]].ravel()
            n = normals(p,t)
            n[rim,1] = 0
            n = unit(n)
        edge = p[k]-p[j]
        s = dot(p[i]-p[j],edge)/dot(edge,edge)
        height = p[i]-p[j]-edge*s[:,None]
        h = length(height)
        mask = h < spacing*minimum
        a,b,c = i[mask],j[mask],k[mask]
        dh = height[mask]*((spacing*minimum/h[mask]-1)[:,None])
        g = np.column_stack([np.bincount(a,v,minlength=len(p))
                            -np.bincount(b,v*(1-s[mask]),minlength=len(p))
                            -np.bincount(c,v*s[mask],minlength=len(p)) for v in dh.T]).astype(float, copy=False)
        if step<rounds*.75:
            d = (edge*(1-spacing/length(edge))[:,None])
            g += .17*np.column_stack([np.bincount(j,v,minlength=len(p))-
                                     np.bincount(k,v,minlength=len(p)) for v in d.T])
        g -= n*dot(n,g)[:,None]
        g[rim,1] = 0
        p = p + .17*g
    return project(p,field,rim)


def even_altitudes(p,t,rim,target=1.522,steps=45):
    # Distribute clearance around a short triangle instead of shaving down
    # the cloth thickness. The boundary and material side stay unchanged.
    for step in range(steps):
        if not step%15:
            h,_ = quality(p,t)
            n = normals(p,t)
            n[rim,1] = 0
            n = unit(n)
            active = t[h<target+.115]
            if not len(active):
                break
            a = active.ravel()
            b = active[:,[1,2,0]].ravel()
            c = active[:,[2,0,1]].ravel()
            velocity = np.zeros_like(p)
        e = p[c]-p[b]
        s = dot(p[a]-p[b],e)/dot(e,e)
        dy = p[a]-p[b]-s[:,None]*e
        h = length(dy)
        near = h<target
        i,j,k = a[near],b[near],c[near]
        f = dy[near]*(target/h[near]-1)[:,None]
        g = np.column_stack([np.bincount(i,v,minlength=len(p))
                            -np.bincount(j,v*(1-s[near]),minlength=len(p))
                            -np.bincount(k,v*s[near],minlength=len(p)) for v in f.T]).astype(float, copy=False)
        # Keep adjacent edges separated where several heights compete.
        distance = length(e)
        short = distance<target*1.175
        d = e[short]*(1-target*1.175/distance[short])[:,None]
        g += .29*np.column_stack([np.bincount(b[short],v,minlength=len(p))
                                -np.bincount(c[short],v,minlength=len(p)) for v in d.T])
        g -= n*dot(n,g)[:,None]
        g[rim,1] = 0
        velocity = .59*velocity+.135*g
        p = p+velocity
    return p


def redistribute(p,t,rim,threshold):
    """Collapse the shortest edge of a sparse selection of crowded faces."""
    h,_ = quality(p,t)
    bad = t[h<threshold]
    if not len(bad):
        return p,t,rim
    d = length(p[bad.ravel()]-p[bad[:,[1,2,0]].ravel()]).reshape(-1,3)
    m = d.argmin(axis=1)
    ii,jj = bad[np.arange(len(bad)),m],bad[np.arange(len(bad)),(m+1)%3]
    live = np.zeros(len(p),bool)
    live[ii] = live[jj] = True
    neighbours = {i:set() for i in np.flatnonzero(live)}
    for a,b,c in t[live[t].any(axis=1)]:
        if live[a]: neighbours[a].update((b,c))
        if live[b]: neighbours[b].update((a,c))
        if live[c]: neighbours[c].update((a,b))
    blocked = set()
    parent = np.arange(len(p))
    moved = np.zeros(len(p),bool)
    for u,v in zip(ii,jj):
        if u in blocked or v in blocked:
            continue
        if rim[v] and not rim[u]:
            u,v = v,u
        if len(neighbours[u]&neighbours[v])!=2-int(rim[u]&rim[v]):
            continue
        if rim[u]==rim[v]:
            p[u] = (p[u]+p[v])*.5
        parent[v] = u
        moved[u] = True
        blocked.update(neighbours[u])
        blocked.update(neighbours[v])
    t = parent[t]
    t = t[(t[:,0]!=t[:,1])&(t[:,1]!=t[:,2])&(t[:,0]!=t[:,2])]
    keep,indices = np.unique(t,return_inverse=True)
    t = indices.reshape(-1,3)
    p,rim,moved = p[keep],rim[keep],moved[keep]
    for _ in range(3):
        moved[t[moved[t].any(axis=1)]] = True
        n = normals(p,t)
        n[rim,1] = 0
        n = unit(n)
        delta = .5*(adjacency(t,rim)@p-p)
        delta -= n*dot(n,delta)[:,None]
        delta[rim,1] = 0
        p[moved] += delta[moved]
        improve(p,t,rim)
    return p,t,rim
