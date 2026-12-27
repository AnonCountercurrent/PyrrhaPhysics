"""Triangulate the zero set of a smooth torso / sleeve field in millimetres.

The two Y planes are real boundaries. Remeshing never welds a sleeve to a
nearby torso, including the narrow air gap immediately below the armpit.
"""
import numpy as np
from scipy.sparse import coo_matrix


def length(v):
    return np.sqrt(np.einsum("ij,ij->i", v, v))


def unit(v):
    return v / np.maximum(1e-12, length(v))[:, None]


def dot(a,b):
    return np.einsum("ij,ij->i", a, b)


def normals(points, faces):
    a,b,c = points[faces.T]
    n = np.cross(b-a,c-a)
    return unit(sum(np.column_stack([np.bincount(ids, col, minlength=len(points))
                                     for col in n.T]) for ids in faces.T))


def quality(points, faces):
    a,b,c = points[faces.T]
    area2 = length(np.cross(b-a,c-a))
    minimum = area2 / np.maximum.reduce([length(b-a),length(c-b),length(a-c)])
    return minimum, area2


def net(field, bottom, top, pitch, cuffs=(), bounds=((-310.,311.),(-180.,180.))):
    y = np.linspace(bottom, top, int(round((top-bottom)/pitch))+1)
    x = np.arange(*bounds[0],pitch)+0.231*pitch
    z = np.arange(*bounds[1],pitch)+0.724*pitch
    f = np.empty((len(x),len(y),len(z)))
    for start in range(0,len(y),16):
        r = slice(start,start+16)
        f[:,r,:] = field(x[:,None,None],y[None,r,None],z[None,None,:])
    f[:,0] = f[:,1]
    f[:,-1] = f[:,-2]
    cut = np.zeros(len(x),int)
    for side, height, gap in cuffs:
        ids = (side*x > gap)
        n = int(np.argmin(np.abs(y-height)))
        cut[ids] = n
        f[ids,:n+1,:] = f[ids,n+1:n+2,:]
    inside = f < 0
    shape = tuple(np.subtract(f.shape,1))
    strides = np.array([shape[1]*shape[2],shape[2],1])
    crossings, cells = [], []
    for axis,values in enumerate((x,y,z)):
        ijk = np.array(np.nonzero(np.diff(inside,axis=axis))).T
        left = f[tuple(ijk.T)]
        right = f[tuple((ijk+np.eye(3,dtype=int)[axis]).T)]
        p = np.column_stack([v[i] for v,i in zip((x,y,z),ijk.T)])
        p[:,axis] += (values[1]-values[0])*left/(left-right)
        b,c = strides[(axis+1)%3],strides[(axis+2)%3]
        if axis != 1:
            # The one-sided cells on open ends acquire their own rim later.
            keep = (ijk[:,1]>cut[ijk[:,0]]) & (ijk[:,1]<len(y)-1)
            ijk,p,left = ijk[keep],p[keep],left[keep]
        quad = (ijk@strides)[:,None] - np.array([0,b,b+c,c])
        quad[left>0] = quad[left>0,::-1]
        crossings.append(p)
        cells.append(quad)
    occupied, inverse = np.unique(np.row_stack(cells).ravel(), return_inverse=True)
    quads = inverse.reshape(-1,4)
    counts = np.bincount(inverse)
    points = np.column_stack([np.bincount(inverse,col.repeat(4))/counts
                              for col in np.row_stack(crossings).T])
    rows = (occupied // strides[1]) % shape[1]
    start = cut[occupied//strides[0]]
    boundary = (rows==start)|(rows==shape[1]-1)
    points[rows==start,1] = y[start[rows==start]]
    points[rows==shape[1]-1,1] = top
    a,b,c,d = points[quads.T]
    flip = length(c-a)>length(d-b)
    quads[flip] = np.roll(quads[flip],1,axis=1)
    triangles = quads[:,[0,1,2,2,3,0]].reshape(-1,3)
    return points,triangles,boundary


def pairs(faces):
    # Return each interior edge once, directed in the first incident face.
    v = faces.ravel()
    w = faces[:,[1,2,0]].ravel()
    u = faces[:,[2,0,1]].ravel()
    keys = np.minimum(v,w).astype(np.int64)*(v.max()+1)+np.maximum(v,w)
    order = np.argsort(keys)
    seq = keys[order]
    if np.any(seq[2:]==seq[:-2]):
        raise ValueError("Ambiguous cell at saddle, change the sampling pitch")
    same = np.nonzero(seq[1:]==seq[:-1])[0]
    left,right = order[same],order[same+1]
    if (v[left]!=w[right]).any():
        raise ValueError("Inverted edge")
    return v[left],w[left],u[left],u[right],left//3,right//3


def improve(points, faces, boundary):
    # Intrinsic Delaunay pass. Change only disjoint pairs, in both faces at
    # once. Large fold and saddle angles cannot be crossed by a new diagonal.
    i,j,k,l,t,s = pairs(faces)
    a,b,c,d = points[i],points[j],points[k],points[l]
    u,v = a-c,b-c
    r,q = b-d,a-d
    m,n = np.cross(u,v),np.cross(r,q)
    loss = dot(u,v)*length(n)+dot(r,q)*length(m)
    keep = (loss < -1e-6) & (dot(m,n)>0) & ~(boundary[k]&boundary[l])
    keep &= dot(np.cross(c-d,a-d),m)>0
    keep &= dot(np.cross(d-c,b-c),m)>0
    candidates = np.flatnonzero(keep)
    if not len(candidates):
        return 0
    ranks = np.argsort(loss[candidates])
    rank = np.empty(len(ranks),int)
    rank[ranks] = np.arange(len(ranks))
    first = np.full(len(faces),len(rank),int)
    np.minimum.at(first,t[candidates],rank)
    np.minimum.at(first,s[candidates],rank)
    ids = candidates[(first[t[candidates]]==rank)&(first[s[candidates]]==rank)]
    faces[t[ids]] = np.column_stack([l[ids],k[ids],i[ids]])
    faces[s[ids]] = np.column_stack([k[ids],l[ids],j[ids]])
    return len(ids)


def project(p, field, boundary):
    x,y,z = p.T
    f = field(x,y,z)
    delta = .025
    grad = np.column_stack([field(x+delta,y,z)-f,field(x,y+delta,z)-f,field(x,y,z+delta)-f])/delta
    grad[boundary,1] = 0
    return p - (f/np.maximum(.0001,dot(grad,grad)))[:,None]*grad


def adjacency(faces, boundary):
    a = faces.ravel()
    b = faces[:,[1,2,0]].ravel()
    i,j = np.r_[a,b],np.r_[b,a]
    keep = ~boundary[i] | boundary[j]
    i,j = i[keep],j[keep]
    adj = coo_matrix((np.ones(len(i)),(i,j)),shape=(len(boundary),)*2).tocsr()
    adj.data[:] = 1
    adj.data /= np.repeat(np.diff(adj.indptr),np.diff(adj.indptr))
    return adj


def smooth(points, faces, boundary, field, rounds=10):
    # Keep samples on the continuous field while relaxing tangentially.
    p = points
    for i in range(rounds):
        if not i or i in (1,2,4,7,10,14):
            improve(p, faces, boundary)
            avg = adjacency(faces,boundary)
        for _ in range(2):
            p = p*.26 + (avg@p)*.74
        p = project(p,field,boundary)
    return p


def refine(points, faces, boundary, project_point):
    a,b,c = faces.T
    edges = np.column_stack((faces.ravel(),faces[:,[1,2,0]].ravel()))
    edge, inverse, counts = np.unique(np.sort(edges,axis=1),axis=0,return_inverse=True,return_counts=True)
    i,j,k = inverse.reshape(-1,3).T + len(points)
    middle = project_point(points[edge].mean(axis=1),counts==1)
    return (np.row_stack((points,middle)),
            np.row_stack([np.column_stack(t) for t in ((a,i,k),(b,j,i),(c,k,j),(i,j,k))]),
            np.r_[boundary,counts==1])
