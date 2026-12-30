"""Conforming midpoint refinement of the test garment, including seam UVs."""
from collections import Counter,defaultdict
import math

from refine import Refinement


def altitude(tri):
    a,b,c = tri
    u,v = [tuple(y-x for x,y in zip(a,p)) for p in (b,c)]
    cross = (u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
    lengths = (sum(x*x for x in u),sum(x*x for x in v),sum((x-y)**2 for x,y in zip(u,v)))
    return math.sqrt(sum(x*x for x in cross)/max(lengths)) if min(lengths)>0 else 0.0


def edges(face):
    return tuple(tuple(sorted((a,b))) for a,b in zip(face,face[1:]+face[:1]))


def local_positions(tri):
    return list(tri)+[tuple((x+y)*0.5 for x,y in zip(tri[i],tri[(i+1)%3])) for i in range(3)]


UNSPLIT = ((0,1,2),)
FULL = ((0,3,5),(3,1,4),(5,4,2),(3,4,5))


def children(mask,points):
    count = sum(mask)
    if not count:
        return UNSPLIT
    if count==3:
        return FULL
    a = mask.index(True) if count==1 else (mask.index(False)+1)%3
    b,c = (a+1)%3,(a+2)%3
    d,e = a+3,b+3
    if count==1:
        return ((a,d,c),(d,b,c))
    # Shared corner at b, then the better diagonal of the residual quad.
    choices = (((d,b,e),(a,d,e),(a,e,c)),((d,b,e),(a,d,c),(d,e,c)))
    return max(choices,key=lambda pattern:min(altitude([points[i] for i in t]) for t in pattern))


def plan(base,points,minimum,selected=None):
    """Select shared edges globally. Tie every UV copy to the same local split."""
    if not math.isfinite(minimum) or minimum<=0:
        raise ValueError("Expected a positive reference altitude")
    if selected is not None:
        selected = set(selected)
        if any(type(i) is not int or not 0<=i<len(base.faces) for i in selected):
            raise ValueError("Invalid face on the intermediate mesh")
    xyz = base.vectors(points)
    incident = defaultdict(list)
    eligible = []
    for i,face in enumerate(base.faces):
        h = altitude([xyz[v] for v in face])
        if not math.isfinite(h) or h<minimum:
            raise ValueError("Base triangle {} is too narrow. Use fewer initial segments.".format(i))
        eligible.append(h>=2*minimum)
        for edge in edges(face):
            incident[edge].append(i)
            if len(incident[edge])>2:
                raise ValueError("Nonmanifold split edge")
    # The selection seeds edges, including those on its boundary. Both
    # incident triangles still share a single split decision and height test.
    split = {e for e,faces in incident.items() if all(eligible[i] for i in faces)
             and (selected is None or not selected.isdisjoint(faces))}
    initial = len(split)
    while True:
        patterns = []
        remove = set()
        for face in base.faces:
            incident_edges = edges(face)
            mask = [e in split for e in incident_edges]
            if all(mask):
                patterns.append(FULL)
            elif not any(mask):
                patterns.append(UNSPLIT)
            else:
                local = local_positions([xyz[i] for i in face])
                result = children(mask,local)
                patterns.append(result)
                if min(altitude([local[i] for i in t]) for t in result)<minimum:
                    remove.update(edge for edge in incident_edges if edge in split)
        if not remove:
            return patterns,dict(initial=initial,split=len(split),removed=initial-len(split),
                                 counts=dict(Counter(len(pattern) for pattern in patterns)))
        split.difference_update(remove)


class Graded(Refinement):
    """Same interpolator as uniform refinement. Only chosen edge midpoints are added."""
    def __init__(self,base,faces,patterns,record=True):
        if len(patterns)!=len(base.faces) or len(base.faces)!=len(faces)*base.segments**2:
            raise ValueError("Expected one split pattern for every base triangle")
        self.segments = n = base.segments*2
        self.size = base.size
        self.parents = [tuple((j,2*w) for j,w in p) for p in base.parents]
        self.barycentric = [(i,a*2,b*2,c*2) for i,a,b,c in base.barycentric]
        self.faces = []
        self.cells = []
        midpoints = {}
        for i,(tri,pattern) in enumerate(zip(base.faces,patterns)):
            parent = i//(base.segments**2)
            roots = faces[parent]
            def bary(id):
                weights = dict(self.parents[id])
                abc = tuple(weights.get(v,0) for v in roots)
                if sum(abc)!=n:
                    raise ValueError("Material support left the original parent triangle")
                return abc
            local = list(tri)
            needed = {k for t in pattern for k in t}
            for k,edge in enumerate(edges(tri),3):
                if k not in needed:
                    local.append(None)
                    continue
                if edge not in midpoints:
                    key = defaultdict(int)
                    for endpoint in edge:
                        for index,num in base.parents[endpoint]:
                            key[index] += num
                    v = len(self.parents)
                    self.parents.append(tuple(sorted(key.items())))
                    self.barycentric.append((parent,*bary(v)))
                    midpoints[edge] = v
                local.append(midpoints[edge])
            for cell in pattern:
                result = tuple(local[k] for k in cell)
                self.faces.append(result)
                if record:
                    self.cells.append((parent,*(w for v in result for w in bary(v)[1:])))
        # In insertion order, after the unchanged intermediate vertices.
        self.midpoints = list(midpoints)


def refine_pair(points,faces,uv_count,uv_faces,segments,minimum,selected=None):
    """Select triangle indices on the half-resolution mesh. None selects all."""
    if type(segments) is not int or not 2<=segments<=64 or segments%2:
        raise ValueError("For local refinement use an even segment count from 2 to 64")
    mesh = Refinement(len(points),faces,segments//2)
    uv = Refinement(uv_count,uv_faces,segments//2)
    patterns,counts = plan(mesh,points,minimum,selected)
    refined = Graded(mesh,faces,patterns)
    refined.stats = counts
    refined.base_faces = faces
    refined.minimum = minimum
    return refined,Graded(uv,uv_faces,patterns,False)


def check_map(mesh):
    n = mesh.segments
    area = [0]*len(mesh.base_faces)
    assert len(mesh.cells)==len(mesh.faces)
    assert len(mesh.faces)==len({tuple(sorted(t)) for t in mesh.faces})
    assert len(mesh.parents)==len(mesh.barycentric)
    assert set(range(len(mesh.parents)))=={v for t in mesh.faces for v in t}
    directed = set()
    boundary = Counter()
    for original in mesh.base_faces:
        boundary.update(edges(original))
    exposed = {edge for edge,count in boundary.items() if count==1}
    for face,cell in zip(mesh.faces,mesh.cells):
        source,u0,v0,u1,v1,u2,v2 = cell
        det = (u1-u0)*(v2-v0)-(u2-u0)*(v1-v0)
        assert det>0
        area[source] += det
        for idx,u,v in zip(face,(u0,u1,u2),(v0,v1,v2)):
            assert min(n-u-v,u,v)>=0
            support = tuple(sorted((i,w) for i,w in zip(mesh.base_faces[source],(n-u-v,u,v)) if w))
            assert mesh.parents[idx]==support
        for a,b in zip(face,face[1:]+face[:1]):
            assert (a,b) not in directed
            directed.add((a,b))
    assert set(area)=={n*n}
    for a,b in directed:
        if (b,a) not in directed:
            indices = {i for j in (a,b) for i,_ in mesh.parents[j]}
            assert tuple(sorted(indices)) in exposed,("Interior crack",a,b)
    return len(exposed)


def test_patterns():
    for i in range(8):
        mask = [bool(i&(1<<j)) for j in range(3)]
        tri = [(0.,0.,0.),(2.,0.,0.),(0.2,1.,0.)]
        points = local_positions(tri)
        template = children(mask,points)
        assert len(template)==1+sum(mask)
        exterior = set()
        total = 0
        for a,b,c in template:
            p,q,r = points[a],points[b],points[c]
            d = (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
            assert d>0
            total += d
            for edge in ((a,b),(b,c),(c,a)):
                if edge[::-1] in exterior:
                    exterior.remove(edge[::-1])
                else:
                    exterior.add(edge)
        assert abs(total-2)<1e-10
        assert exterior=={e for j,on in enumerate(mask) for e in (
            ((j,3+j),(3+j,(j+1)%3)) if on else ((j,(j+1)%3),))}
    xyz = [(0,0,0),(4,0,0),(0,4,0),(2.6,2.6,0)]
    faces = [(0,1,2),(2,1,3)]
    uv_faces = [(0,1,2),(3,4,5)]
    mesh,uv = refine_pair(xyz,faces,6,uv_faces,4,0.35)
    assert check_map(mesh)==4 and len(mesh.faces)==len(uv.faces)
    assert 8<len(mesh.faces)<32 and len(uv.parents)>len(mesh.parents)
    pts = mesh.vectors(xyz)
    mapped = uv.vectors([xyz[i] for f in faces for i in f])
    for tri,ids in zip(mesh.faces,uv.faces):
        assert altitude([pts[i] for i in tri])>=0.35
        for a,b in zip(tri,ids):
            assert pts[a]==mapped[b]
    empty,_ = refine_pair(xyz,faces,6,uv_faces,2,0.1,[])
    assert not empty.midpoints and empty.faces==faces
    local,seam = refine_pair(xyz,faces,6,uv_faces,2,0.1,[0])
    assert check_map(local)==4 and len(local.faces)==len(seam.faces)==6
    assert len(local.midpoints)==3 and len(seam.midpoints)==4
    for selection in ([-1],[2],[True]):
        try:
            refine_pair(xyz,faces,6,uv_faces,2,0.1,selection)
        except ValueError:
            continue
        raise AssertionError("Invalid face selection accepted")
    for n,h in ((4,5),(4,-1),(3,0.2),(6,float("nan"))):
        try:
            refine_pair(xyz,faces,6,uv_faces,n,h)
        except ValueError:
            continue
        raise AssertionError("Invalid segment count or minimum accepted")


if __name__=="__main__":
    test_patterns()
    print("Conforming local splits, wedge attributes and all transition cases passed.")
