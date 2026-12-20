"""Normal-line clearance bounds for a pair of bodies and a folded sheet (millimetres)."""
from typing import NamedTuple

import numpy as np


DEPTH_EPS = 1.e-6
EDGE_EPS = 1.e-9
PARALLEL = 1.e-10
MAX_LAYERS = 12


class Grid:
    """Regular pixel centers plus exact, off-grid probes."""
    def __init__(self, x, y, extra=()):
        self.x = np.asarray(x, dtype=float)
        self.y = np.asarray(y, dtype=float)
        assert np.all(np.diff(self.x)>0) and np.all(np.diff(self.y)>0)
        self.xy = np.column_stack([v.ravel() for v in np.meshgrid(self.x, self.y)])
        self.count = len(self.xy)
        if len(extra):
            self.xy = np.vstack((self.xy, extra))
        assert self.xy.shape[1]==2 and np.isfinite(self.xy).all()

    def candidates(self, tri):
        lower = tri[:,:,:2].min(axis=1) - DEPTH_EPS
        upper = tri[:,:,:2].max(axis=1) + DEPTH_EPS
        a,b = (np.searchsorted(self.x,s[:,0],side=mode)
               for s,mode in ((lower,"left"),(upper,"right")))
        c,d = (np.searchsorted(self.y,s[:,1],side=mode)
               for s,mode in ((lower,"left"),(upper,"right")))
        sizes = (b-a)*(d-c)
        ids = np.repeat(np.arange(len(tri)), sizes)
        offset = np.arange(len(ids)) - (np.cumsum(sizes)-sizes)[ids]
        j,i = np.divmod(offset, (b-a)[ids])
        rays = a[ids]+i + (c[ids]+j)*len(self.x)
        if len(self.xy) > self.count:
            p = self.xy[self.count:,None,:]
            q,f = np.nonzero(np.all((p>=lower)&(p<=upper),axis=2))
            ids = np.concatenate((ids,f))
            rays = np.concatenate((rays,self.count+q))
        return ids,rays


class Hit(NamedTuple):
    z: float
    face: int
    sign: int
    bary: tuple


def closed_fan(keys, adjacent):
    """Require complete, consistently wound support at an exact edge or vertex."""
    if len(keys)==2:
        a,b = keys
        edges = [(tri[i],tri[(i+1)%3]) for tri in adjacent for i in range(3)]
        return len(adjacent)==2 and (a,b) in edges and (b,a) in edges
    if len(keys)!=1:
        return False
    center, = keys
    ring = {}
    for tri in adjacent:
        k = tri.index(center)
        u,v = tri[(k+1)%3],tri[(k+2)%3]
        if u in ring or u==v:
            return False
        ring[u] = v
    if len(ring)<3:
        return False
    start = next(iter(ring))
    current = start
    while current in ring:
        current = ring.pop(current)
    return current==start and not ring


def merge(hits, faces):
    """Coincident crossings need common topological support. Ambiguity rejects the line."""
    hits.sort()
    out = []
    i = 0
    while i<len(hits):
        first = hits[i]
        if first.sign==0:
            return None
        end = i+1
        while end<len(hits) and hits[end].z-first.z <= DEPTH_EPS:
            end += 1
        if end>i+1 or min(first.bary)<=EDGE_EPS:
            group = hits[i:end]
            if any(h.sign!=first.sign for h in group):
                return None
            support = {tuple(sorted(v for w,v in zip(h.bary,faces[h.face]) if w>EDGE_EPS))
                       for h in group}
            if len(support)!=1 or not closed_fan(support.pop(),[faces[h.face] for h in group]):
                return None
        out.append(first)
        i = end
    return out


def raster(grid, vertices, faces):
    tri = vertices[faces]
    face,ray = grid.candidates(tri)
    x = tri[face,0]
    u = tri[face,1]-x
    v = tri[face,2]-x
    p = grid.xy[ray]-x[:,:2]
    n = np.cross(u,v)
    det = n[:,2]
    normal = np.linalg.norm(n,axis=1)
    flat = (normal==0) | (abs(det)<=PARALLEL*normal)
    den = np.where(flat,1.,det)
    b = (p[:,0]*v[:,1]-p[:,1]*v[:,0])/den
    c = (p[:,1]*u[:,0]-p[:,0]*u[:,1])/den
    a = 1-b-c
    ok = ~flat & (np.minimum(np.minimum(a,b),c)>=-EDGE_EPS)
    z = x[:,2]+b*u[:,2]+c*v[:,2]
    groups = [[] for _ in grid.xy]
    for q,f,h,s,r0,r1,r2 in zip(*(field[ok].tolist() for field in
                                  (ray,face,z,np.sign(det).astype(int),a,b,c))):
        groups[q].append(Hit(h,f,s,(r0,r1,r2)))
    # Collinear projections can have a long bounding box. Only reject lines on the edge.
    if flat.any():
        bad = np.flatnonzero(flat)
        for k in range(3):
            left = tri[face[bad],k,:2]
            edge = tri[face[bad],(k+1)%3,:2]-left
            loc = grid.xy[ray[bad]]-left
            t = (loc*edge).sum(axis=1)/np.maximum((edge*edge).sum(axis=1),1.e-30)
            dist = np.linalg.norm(loc-np.clip(t,0.,1.)[:,None]*edge,axis=1)
            for q in ray[bad[dist<=DEPTH_EPS]]:
                groups[q].append(Hit(0.,0,0,()))
    cells = faces.tolist()
    return [merge(h,cells) if h else [] for h in groups]


def independent(hits, faces):
    """Longest ordered subset using disjoint triangles, capped before exponential work."""
    if len(hits)<=1:
        return tuple(range(len(hits)))
    vertices = [frozenset(faces[h.face]) for h in hits]
    best = ()
    def visit(i, used, choice):
        nonlocal best
        if len(choice)+len(vertices)-i <= len(best):
            return
        if i==len(vertices):
            best = choice
            return
        if not (vertices[i]&used):
            visit(i+1,used|vertices[i],choice+(i,))
        visit(i+1,used,choice)
    visit(0,frozenset(),())
    return best


class Line(NamedTuple):
    lower: Hit
    upper: Hit
    inside: list
    selected: tuple
    span: float
    required: float
    slack: float


def measure(back,front,cloth,faces,thickness,radii,tolerance):
    if back is None or front is None or cloth is None:
        return "ambiguous"
    if not back or not front:
        return "outside"
    if any(len(h)!=2 or h[0].sign!=-1 or h[-1].sign!=1 for h in (back,front)):
        return "boundary"
    lower,upper = back[-1],front[0]
    length = upper.z-lower.z
    if length<=DEPTH_EPS:
        return "blocked"
    if any(min(abs(h.z-lower.z),abs(h.z-upper.z))<=DEPTH_EPS for h in cloth):
        return "touching"
    inside = [h for h in cloth if lower.z<h.z<upper.z]
    if len(inside)>MAX_LAYERS:
        return "crowded"
    selected = independent(inside, faces)
    # Relax every internal separation by the same tolerance for a conservative bound.
    needed = sum(radii)+thickness*len(selected)-(len(selected)+1)*tolerance if selected else 0.
    return Line(lower,upper,inside,selected,length,needed,length-needed)


def export_hit(hit, faces):
    return dict(face=hit.face, vertices=faces[hit.face].tolist(), bary=hit.bary,
                normalSign=hit.sign, depthMm=hit.z)


def describe(line, xy, meshes):
    report = dict(xMm=float(xy[0]),tangentMm=float(xy[1]))
    if isinstance(line,str):
        return dict(report,state=line)
    return dict(report,state="measured",spanMm=line.span,requiredMm=line.required,slackMm=line.slack,
                back=export_hit(line.lower,meshes[0][1]),front=export_hit(line.upper,meshes[1][1]),
                cloth=[export_hit(h,meshes[2][1]) for h in line.inside],selected=line.selected,
                intervalsMm=np.diff([line.lower.z]+[h.z for h in line.inside]+[line.upper.z]).tolist())
