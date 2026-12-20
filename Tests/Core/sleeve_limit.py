"""Test contact-limited static pose reduction against an independent post-check."""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import subprocess
import time
from uuid import uuid4

import numpy as np

from sleeve_fit import candidates, inputs, metrics, probe, normals
from sleeve_normals import Pattern, Snapshot, load


def guard(folder,program,targets,skin,rest,faces,body,bf):
    source = folder/"guard.bin"
    out = folder/"restricted.bin"
    with source.open("xb") as f:
        for x,tri in [(skin,faces),(body,bf)]:
            f.write(struct.pack("<II",len(x),len(tri)))
            np.asarray(x,"<f4").tofile(f)
            np.asarray(tri,"<u4").tofile(f)
        np.asarray(rest,"<f4").tofile(f)
        f.write(struct.pack("<I",len(targets)))
        for points,area,smooth,count,amin,emin in targets.values():
            f.write(struct.pack("<ddidd",area,smooth,count,amin,emin))
            np.asarray(points,"<f4").tofile(f)
    start = time.perf_counter()
    p = subprocess.run([str(program),str(source),str(out)],timeout=240,capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8","replace"))
    table = list(csv.DictReader(io.StringIO(p.stdout.decode("ascii"))))
    duration = time.perf_counter()-start
    assert len(table)==len(targets)
    arrays = np.fromfile(out,"<f4").reshape(len(targets),len(skin),3)
    return dict(zip(targets,arrays.astype(float))),table,duration


def trial(path,program,quick=False,sweep=False):
    source = load(path)
    args,body,bf = inputs(path)
    faces = args["faces"]
    initial = args["skin"]
    rest = Snapshot(path,Pattern(True)).low
    cases = candidates(args["high"],initial,args["obs"])
    trials = {}
    for name in (["fit0.03"] if quick else ["anchor","fit0.03","fit0.1"]):
        for s in ([.2] if quick else [0.,.05,.2,.6]):
            tag = name+"-s{:g}".format(s)
            trials[tag] = cases[name],.20,s,100,.21,.4
    if sweep:
        trials = {"a{:g}-e{:g}-s{:g}".format(a,e,s):(cases["fit0.03"],.20,s,100,a,e)
                  for a in (.15,.2,.25) for e in (.32,.4,.48) for s in (0.,.2)}
    folder = path.parent/("correct-"+uuid4().hex[:8])
    folder.mkdir()
    positions,table,seconds = guard(folder,program.with_name("GuardProbe.exe"),trials,initial,
                                   rest,faces,body,bf)
    checks = probe(folder,program,positions,faces,body,bf,gap=1.,budget=0.)
    report = dict(source=source,sample=path.name,seconds=seconds,settings=dict(gapMm=1.,limitMm=0.),cases={})
    for (key,(candidate,row)),solver in zip(checks.items(),table):
        assert candidate is not None and row["delta"]==row["cuts"]==0 and row["self"]>=1.
        assert np.array_equal(candidate,positions[key])
        a,b = [normals(x,faces) for x in [initial,candidate]]
        min_signed = float(np.min(np.sum(a*b,axis=1)/np.sum(a*a,axis=1)))
        after = metrics(candidate,**args)
        assert min_signed>.19 and after["opposite"]==0
        relerr = np.linalg.norm(candidate-trials[key][0],axis=1)*1000
        worst = int(relerr.argmax())
        print(key,solver["iterations"],*[round(v,3) for v in (row["body"],row["self"],min_signed,
              after["ratioMin"],after["ratioMax"],after["mm"]["p95"],after["elbowMm"]["p95"],
              after["rmsMm"],after["normalDeg"]["p95"],float(relerr.max()))],worst,flush=True)
        file = folder/(key+".f32")
        with file.open("xb") as f:
            candidate.astype("<f4").tofile(f)
        report["cases"][key] = dict(after=after,contact=row,solver=solver,settings=list(trials[key][1:]),signedMin=min_signed,
                                  worstVertex=worst,worstLagMm=float(relerr.max()),
                                  digest=sha256(file.read_bytes()).hexdigest())
    with (folder/"metrics.json").open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
    print(round(seconds,2),source["pose"],folder.name)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("program",type=Path)
    parser.add_argument("samples",nargs="+",type=Path)
    parser.add_argument("--quick",action="store_true")
    parser.add_argument("--sweep",action="store_true")
    args = parser.parse_args()
    for path in args.samples:
        trial(path,args.program,args.quick,args.sweep)
