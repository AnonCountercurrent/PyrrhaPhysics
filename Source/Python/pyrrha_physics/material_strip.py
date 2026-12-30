"""Trace a regular triangulated strip and place release boundaries in rest arc length."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from hashlib import sha256
import json
import math

from maya import cmds
from maya.api import OpenMaya as om

from . import scene
from .fidelity import mesh_at
from .i18n import tr


def _invalid():
    raise ValueError(tr("请选完整端排。只支持连续、等列数、无分叉的三角形条带。"))


def _chain(group, links):
    neighbors = {i:group & links[i] for i in group}
    ends = sorted(i for i,v in neighbors.items() if len(v)==1)
    if len(ends)!=2 or any(len(v) not in (1,2) for v in neighbors.values()):
        _invalid()
    row = [ends[0]]
    while row[-1]!=ends[1]:
        step = neighbors[row[-1]]-set(row[-2:])
        if len(step)!=1:
            _invalid()
        row.append(step.pop())
    if len(row)!=len(group):
        _invalid()
    return row


def trace(count, triangles, edge):
    """Multi-source distances give candidate rows. Prove each cell before accepting them."""
    if (len(edge)<2 or len(edge)!=len(set(edge)) or min(edge)<0 or max(edge)>=count
            or count%len(edge) or count<=len(edge) or len(triangles)%3):
        _invalid()
    links = [set() for _ in range(count)]
    directed = set()
    for offset in range(0,len(triangles),3):
        a,b,c = triangles[offset:offset+3]
        if min(a,b,c)<0 or max(a,b,c)>=count or len({a,b,c})!=3:
            _invalid()
        for i,j in ((a,b),(b,c),(c,a)):
            if (i,j) in directed:
                _invalid()
            directed.add((i,j))
            links[i].add(j)
            links[j].add(i)
    known, group, rows = set(), set(edge), []
    while group:
        if len(group)!=len(edge):
            _invalid()
        row = _chain(group,links)
        if rows:
            pair = lambda line: all(a in links[b] for a,b in zip(rows[-1],line))
            if not pair(row):
                row.reverse()
                if not pair(row):
                    _invalid()
        rows.append(row)
        known.update(group)
        group = {v for i in group for v in links[i] if v not in known}
    if len(known)!=count:
        _invalid()
    coords = {v:(i,j) for i,row in enumerate(rows) for j,v in enumerate(row)}
    cells = defaultdict(list)
    for offset in range(0,len(triangles),3):
        uv = tuple(coords[v] for v in triangles[offset:offset+3])
        s,t = zip(*uv)
        if max(s)!=min(s)+1 or max(t)!=min(t)+1:
            _invalid()
        cells[min(s),min(t)].append((offset//3,uv))
    if len(cells)!=(len(rows)-1)*(len(edge)-1):
        _invalid()
    for entries in cells.values():
        if len(entries)!=2:
            _invalid()
        diagonal = set(entries[0][1]) & set(entries[1][1])
        if len(diagonal)!=2:
            _invalid()
        (a,b),(c,d) = diagonal
        if a==c or b==d:
            _invalid()
    return rows, cells


def _center(points,row):
    a,b = points[row[(len(row)-1)//2]],points[row[len(row)//2]]
    return a+(b-a)*.5


def _digest(data):
    return sha256(json.dumps(data,separators=(",",":"),allow_nan=False).encode()).hexdigest()


class Strip:
    def __init__(self,cloth,edge,end=None):
        self.cloth = cloth
        self.meta = meta = scene.validation_info(cmds.pyrValidate(cloth=cloth))
        self.rest = cmds.getAttr(cloth+".restFrame")
        if self.rest!=meta["start"]:
            raise ValueError(tr("请先在解算起帧记录静止形状。"))
        mesh,matrix = mesh_at(meta["source"],self.rest)
        counts,triangles = mesh.getTriangles()
        if mesh.numVertices!=meta["vertices"] or not all(n==1 for n in counts):
            _invalid()
        points = [p*matrix for p in mesh.getPoints(om.MSpace.kObject)]
        self.rows,self.cells = trace(len(points),list(triangles),edge)
        if end is not None and sorted(end)!=sorted(self.rows[-1]):
            _invalid()
        self.width = [0.]*len(points)
        for row in self.rows:
            across = [0.]
            for a,b in zip(row,row[1:]):
                distance = points[a].distanceTo(points[b])
                if not math.isfinite(distance) or distance<1.e-8:
                    _invalid()
                across.append(across[-1]+distance)
            for v,x in zip(row,across):
                self.width[v] = x/across[-1]
        self.fixed = set(cmds.getAttr(cloth+".fixedVertices") or [])
        self.centers = [_center(points,row) for row in self.rows]
        self.mm = [0.]
        for a,b in zip(self.centers,self.centers[1:]):
            d = 10*a.distanceTo(b)
            if not math.isfinite(d) or d<1.e-6:
                _invalid()
            self.mm.append(self.mm[-1]+d)
        self.arc = [x/self.mm[-1] for x in self.mm]
        self.fingerprint = _digest([meta["clothId"],meta["topologyHash"],self.rest,self.rows,
                                    self.mm,self.width,sorted(self.fixed)])

    def boundary(self,s):
        if not 0<=s<=1:
            _invalid()
        i = bisect_left(self.arc,s)
        return i-1 if i and s-self.arc[i-1]<self.arc[i]-s else i

    def support(self,s,v):
        """Barycentric coordinates in actual driver triangle order. Clamp transverse trim."""
        if not 0<=s<=1 or not math.isfinite(v):
            _invalid()
        i = max(0,min(len(self.rows)-2,bisect_right(self.arc,s)-1))
        along = i+(s-self.arc[i])/(self.arc[i+1]-self.arc[i])
        across = max(0.,min(1.,v))*(len(self.rows[0])-1)
        j = min(int(across),len(self.rows[0])-2)
        for face,uv in self.cells[i,j]:
            (a,b),(c,d),(e,f) = uv
            den = (d-f)*(a-e)+(e-c)*(b-f)
            x = ((d-f)*(along-e)+(e-c)*(across-f))/den
            y = ((f-b)*(along-e)+(a-e)*(across-f))/den
            weights = (x,y,1-x-y)
            if min(weights)>=-1.e-9:
                bounded = [max(0.,w) for w in weights]
                return (face,)+tuple(w/sum(bounded) for w in bounded)
        _invalid()

    def region(self,lo,hi):
        if not 0<=lo<hi<=1:
            _invalid()
        first = self.boundary(lo)
        stop = len(self.rows) if hi==1 else self.boundary(hi)
        return first,stop

    def anchors(self,wrap,expected=None):
        """Return material coordinates of the stored wrap supports, in display vertex order."""
        if (cmds.getAttr(wrap+".boundClothId")!=self.meta["clothId"]
                or cmds.getAttr(wrap+".sourceTopology")!=self.meta["topologyHash"]):
            raise ValueError(tr("回绑与当前条带不匹配。"))
        samples = cmds.pyrWrapAnchors(wrap)
        if expected is not None and 6*len(expected)!=len(samples):
            raise ValueError(tr("回绑与当前条带不匹配。"))
        coords = {face:uv for entries in self.cells.values() for face,uv in entries}
        out = []
        for k in range(0,len(samples),6):
            face,x,y,z,distance,gap = samples[k:k+6]
            uv = coords[int(face)]
            along = sum(w*p[0] for w,p in zip((x,y,z),uv))
            across = sum(w*p[1] for w,p in zip((x,y,z),uv))
            mm = sum(w*self.mm[p[0]] for w,p in zip((x,y,z),uv))
            item = dict(vertex=k//6,face=int(face),row=along,column=across,mm=mm,
                        s=mm/self.mm[-1],distanceMm=distance,gapMm=gap)
            if expected is not None:
                s,v = expected[k//6]
                if not 0<=s<=1 or not math.isfinite(v):
                    _invalid()
                item.update(expectedS=s,arcErrorMm=abs(s*self.mm[-1]-mm),
                            columnError=abs(across-max(0.,min(1.,v))*(len(self.rows[0])-1)))
            out.append(item)
        return out
