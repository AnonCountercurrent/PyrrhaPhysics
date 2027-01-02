"""Material-local seam previews, locked edge budgets and exact zipper boundaries."""
import hashlib
import json
import math
import struct
import subprocess
import sys


def surface(points, triangles, stamp):
    xyz = [v*.001 for p in points for v in p]
    return dict(stamp=stamp, positions=xyz, triangles=triangles, uvCount=0, uvCorners=[],
                thickness=.001, selfContact=True)


def chain(m, ids):
    count = len(m['positions'])//3
    values = [count]+m["triangles"]
    topology = hashlib.sha256(struct.pack("<{}I".format(len(values)), *values)).hexdigest()
    d = [0.]
    points = m["positions"]
    for u, v in zip(ids, ids[1:]):
        d.append(d[-1]+1000*math.sqrt(sum((points[3*u+j]-points[3*v+j])**2 for j in range(3))))
    arc = [int(.5+x/d[-1]*1.e9) for x in d] if len(d)>1 else []
    return dict(clothId=m['stamp'], topology=topology, ids=ids, arc=arc, distanceMm=d)


def request(a, b, mesh, other=None):
    binding = dict(saved=False, id="test", enabled=True, reverse=False,
                   forwardMm2=1., reverseMm2=4., a=chain(mesh, a), b=chain(other or mesh, b),
                   stiffness=100., gap=0., delay=4, close=10, zip=16, hold=9, frame=1., substeps=6)
    q = dict(schemaVersion=1, binding=binding, start=1, mesh=mesh, options=dict(flip=False, marks=[]))
    if other:
        q["other"] = other
    return q


def panel(n, length, sign):
    points = [(sign*(7.5+10*j), length*(i/n-.5), 0.) for j in range(7) for i in range(n+1)]
    triangles = []
    for j in range(6):
        for i in range(n):
            a = j*(n+1)+i
            b = a+n+1
            triangles.extend([a,b,b+1,a,b+1,a+1])
    return surface(points, triangles, "left" if sign<0 else "right")


def make(na=8, nb=4, length=175., swap=False):
    a, b = panel(na,length,-1), panel(nb,175.,1)
    sa, sb = list(range(na+1)), list(range(nb+1))
    return request(sb,sa,b,a) if swap else request(sa,sb,a,b)


def run(q, failure=False):
    p = subprocess.run([sys.argv[1],"seam","--input","-"], input=json.dumps(q).encode(),
                       stdout=subprocess.PIPE, timeout=20)
    result = json.loads(p.stdout.splitlines()[-1])
    assert p.returncode == (1 if failure else 0), str(result)[:360]
    assert result["phase"] == ("failed" if failure else "complete")
    return result


def check():
    for z, start, step in ((16,10,61),(-16,14,85),(0,4,25)):
        q = make()
        q["binding"]["zip"] = z
        q["options"]["marks"] = [[2,2]]
        result = run(q)
        assert result["arcA"][2] == result["arcB"][2] == 375000000
        t, = [t for t in result["lines"] if t[1] == 2 and not t[5]]
        assert t[2:4] == [2,2] and t[6] == .375 and t[8:11] == [start,step,step-1+60]
        assert t[13:] == [.25, .5]  # Both original coordinates survive the trial.
        assert result["lastStep"] == (234 if z else 138)
        if z == 16:
            x, = [t for t in result["lines"] if t[1] == 4 and not t[5]]
            assert abs(x[8]-13.333333328)<1.e-12 and x[9] == 80
        assert len(result["segments"]) == 2 and result["slackMm"] == 1.
    q["binding"].update(hold=0, close=0)
    assert run(q)["lastStep"] == 0
    q["options"]["flip"] = True
    q["options"]["marks"] = []
    assert run(q)["lines"][0][2] == 4
    for marks in [[[0,2]], [[2,4]], [[12,3]], [[1,1],[2,2]], [[2,2],[2,2]], [[1]], [[2,3,5]]]:
        q["options"]["marks"] = marks
        run(q,True)
    q = make()
    q["binding"]["saved"] = True
    q["binding"]["a"]["distanceMm"][2] = 45.
    assert run(q)["arcA"][2] == 250000000
    q["binding"]["a"]["arc"][1] = 0
    run(q,True)
    q = make()
    q["binding"]["a"]["topology"] = "changed"
    run(q,True)
    for n, budget in ((14,44),(28,86)):
        for swap in (False,True):
            q = make(n,n//2,210.,swap)
            q["options"]["locked"] = dict(budget=budget,axis=0,marginMm=0,audit=True)
            result = run(q)
            assert len(result["lines"]) == n+1
            for i, choice in enumerate(result["choices"]):
                assert choice["same"] and choice["addedA"]+choice["addedB"] == budget
                assert choice["addedA"] == ([0,budget] if swap else [budget,0])[i] if i<2 else (
                    choice["addedA"] == budget//2)
                for key in ("a","b"):
                    ids = q["binding"][key]["ids"]
                    forbidden = set(zip(ids,ids[1:]))
                    assert forbidden.isdisjoint(tuple(pair) for pair in choice[key]["midpoints"])
    q["options"]["locked"]["budget"] = 999999
    assert all(c["addedA"]+c["addedB"] < 999999 for c in run(q)["choices"])
    q["options"]["flip"] = True
    run(q,True)
    q = make()
    for key in ("a","b"):
        q["binding"][key].update(ids=[0],arc=[],distanceMm=[0.])
    tack = run(q)
    assert len(tack["lines"])==1 and tack["lastStep"]==138 and not tack["segments"]
    q["options"]["marks"] = [[0,0]]
    run(q,True)
    print("Seam schedule, local indices, directional trials and locked panels passed")


if __name__ == "__main__":
    check()
