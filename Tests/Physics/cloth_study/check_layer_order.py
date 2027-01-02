"""Regression cases for the five-line LayerOrder research preview."""
import argparse
import csv
import json
from pathlib import Path
import subprocess


def sheet(name,z,thickness=1.,size=20.,x=0.,y=0.):
    points = [[x+i*size,y+j*size,z] for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]]
    return dict(id=name,frame=0,pointsMm=points,triangles=[0,1,2,0,2,3],thicknessMm=thickness)


def join(patches):
    points, triangles = [], []
    for p in patches:
        triangles.extend(i+len(points) for i in p["triangles"])
        points.extend(p["pointsMm"])
    return dict(patches[0],pointsMm=points,triangles=triangles)


def region(center=(0.,0.,1.),normal=(0.,0.,1.),length=8.,offset=3.,axis=(1.,0.,0.)):
    return dict(centerMm=center,normal=normal,axis=axis,halfLengthMm=length,offsetMm=offset)


def request(a,b,regions,inner="lining"):
    return dict(schema="study.order.1",layers=[a,b],regions=regions,inner=inner)


def run(build, root, name, doc, rejection=None):
    where = root/name
    where.mkdir(parents=True)
    path = where/"request.json"
    out = where/"result.json"
    with path.open("x", encoding="utf8") as f:
        json.dump(doc,f,indent=2,allow_nan=False)
    cmd = [build/"Release/PyrrhaLayerOrder.exe",path,out]
    r = subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,cwd=where,
                       timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
    message = r.stdout.decode(errors="replace")
    if rejection and r.returncode and rejection in message and not out.exists():
        return message.strip()
    if r.returncode or rejection:
        raise RuntimeError(name+" "+message)
    return json.loads(out.read_bytes())


def check(value, message):
    if not value:
        raise ValueError(message)


def describe(case, result, records, lines):
    for k,r in enumerate(result["regions"]):
        row = dict(case=case,region=k,frame=result["frame"],state=r["state"],valid=r["valid"],
                   **result["clearance"])
        d = r["lines"][0]
        records.append(dict(row,deltaMm=d["deltaMm"],center=d["state"],inner=d["inner"]["state"],
                            outer=d["outer"]["state"]))
        for j,q in enumerate(r["lines"]):
            for name in ("inner","outer"):
                obj = q[name]
                for h in obj["hits"] or [{}]:
                    lines.append(dict(case=case,region=k,ray=j,side=name,garment=obj["id"],startM=q["startM"],
                                      endM=q["endM"],hit=obj["state"],state=q["state"],deltaMm=q["deltaMm"],
                                      count=len(obj["hits"]),**h))


def check_all(build, root):
    rows, lines = [], []
    a, b = sheet("lining",0.), sheet("outer",2.,.6)
    def verify(case, first=a, second=b, ray=None, verdict="uncertain", valid=0, clear=True, center=None):
        result = run(build,root,case,request(first,second,[ray or region()]))
        describe(case,result,rows,lines)
        item = rows[-1]
        check((item["state"],item["valid"],item["allClear"]) == (verdict,valid,clear), str(item))
        if center:
            check(center in [item["inner"],item["outer"],item["center"]], str(item))
        return result
    normal = verify("ordered",verdict="ordered",valid=5)
    swapped = verify("swapped",b,a,verdict="ordered",valid=5)
    check(normal == swapped, "Submission order changed physical identity")
    verify("reversed",sheet("lining",2.),sheet("outer",0.,.6),verdict="reversed",valid=5)
    verify("reverseNormal",ray=region(normal=(0.,0.,-1.)),verdict="reversed",valid=5)
    verify("winding",dict(a,triangles=[0,2,1,0,3,2]),verdict="ordered",valid=5)
    for row in rows:
        check(abs(row["gapMm"]-1.2)<1.e-5 and abs(abs(row["deltaMm"])-2.)<1.e-5, str(row))
    verify("oblique",ray=region(normal=(1.,0.,1.)),verdict="ordered",valid=5)
    check(abs(rows[-1]["deltaMm"]-8.**.5)<1.e-5, "Oblique depth treated as a clearance")
    for z in [.8,.71]:
        verify("blocked"+str(z),second=sheet("outer",z,.6),verdict="ordered",valid=5,clear=False)
    verify("coincident",second=sheet("outer",0.,.6),clear=False,center="precision")
    verify("endpoint",ray=region(length=1.),center="endpoint")
    verify("coplanar",ray=region((.3,1.,0.),(1.,0.,0.),axis=(0.,1.,0.)),center="coplanar")
    verify("nearTangent",ray=region((.3,1.,0.),(1.,0.,.00001),axis=(0.,1.,0.)),center="tangent")
    verify("open",ray=region(center=(19.,1.,1.)),valid=4)
    # At 20 mm the float mesh ends just short of the exact double endpoint.
    verify("roundedEdge",ray=region(center=(20.,0.,1.)),valid=1,center="missing")
    verify("edge",first=sheet("lining",0.,size=31.25),second=sheet("outer",2.,.6,31.25),
           ray=region(center=(31.25,0.,1.)),valid=1,center="ambiguous")
    verify("fold",second=join([b,sheet("outer",4.,.6)]),center="multiple")
    centers = [(0.,0.), (3.,0.), (-3.,0.), (0.,3.), (0.,-3.)]
    def fragments(points, flip=False):
        return join([sheet("outer",-2. if flip and x==0. and y==0. else 2.,.6,.9,x,y) for x,y in points])
    verify("hole",second=fragments(centers[1:]),valid=4,center="missing")
    verify("conflict",second=fragments(centers,True),valid=5)
    shift = 8192.*1000
    far = verify("distant",first=sheet("lining",shift),second=sheet("outer",shift+2.,.6),
                 ray=region((0.,0.,shift+1.)),center="precision")
    check(far["regions"][0]["lines"][0]["deltaMm"] is None,"Uncertain reading was published")
    verify("parallelShift",first=sheet("lining",0.,x=shift),second=sheet("outer",2.,.6,x=shift),
           ray=region((shift,0.,1.)),verdict="ordered",valid=5)
    for name,doc,msg in [("badId",request(a,b,[region()],"other"),"Unknown inner"),
                         ("badNormal",request(a,b,[region(normal=(0,0,0))]),"nonzero"),
                         ("badSpan",request(a,b,[region(length=0.)]),"span"),
                         ("badFrame",request(a,dict(b,frame=1),[region()]),"frame range")]:
        err = run(build,root,name,doc,msg)
        rows.append(dict(case=name,state="rejected",detail=err))
    return rows, lines


def export(root,rows,lines):
    for name,items in [("summary",rows),("rays",lines)]:
        columns = list(dict.fromkeys(k for v in items for k in v))
        with (root/(name+".csv")).open("x", encoding="utf-8-sig", newline="") as f:
            table = csv.DictWriter(f,columns)
            table.writeheader()
            table.writerows(items)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("build", type=Path)
    cli.add_argument("dest", type=Path)
    a = cli.parse_args()
    outcomes, hits = check_all(a.build.resolve(),a.dest.resolve())
    export(a.dest,outcomes,hits)
    print(len(outcomes), "cases passed")
