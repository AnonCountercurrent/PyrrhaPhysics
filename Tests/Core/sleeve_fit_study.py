"""Verify the native material solve against SciPy, then remeasure the guarded pose."""
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import numpy as np

from sleeve_fit import candidates, inputs, observations, metrics
from sleeve_normals import Pattern, Snapshot, load
from sleeve_verify import distance, self_distance, shape_stats


def run(program, path):
    take = load(path)
    pattern = Pattern(True)
    ref = Snapshot(path, pattern)
    out = path.parent/("native-fit-"+uuid4().hex[:8])
    out.mkdir()
    binary = out/"trial.bin"
    process = subprocess.run([str(program), str(ref.folder/"snapshot.json"), str(binary)],
                             capture_output=True, timeout=240)
    if process.returncode:
        raise RuntimeError(process.stderr.decode("utf-8", "replace"))
    row, = csv.DictReader(io.StringIO(process.stdout.decode("ascii")))
    native = {k:float(v) for k,v in row.items()}
    raw, fitted = np.fromfile(binary, "<f4").reshape(2,len(ref.low),3).astype(float)
    args, body, bf = inputs(path)
    # Compare using the exact float precision consumed by the production core.
    src, _, dst, _, _, _ = ref.at(take["frames"][0])
    args.update(high=src.astype("<f4").astype(float),skin=dst.astype("<f4").astype(float),
                obs=observations(pattern,pattern.refine(ref.n)[0],ref.high.astype(float)))
    expected = candidates(args["high"],args["skin"],args["obs"])["fit0.03"]
    max_delta = float(np.max(np.linalg.norm(expected-raw,axis=1)))
    assert max_delta<2e-7 and native["residual"]<=1e-10
    assert native["budget"]<=.08
    before = metrics(raw,**args)
    after = metrics(fitted,**args)
    faces = args["faces"]
    margin = distance(fitted[faces],body[bf].astype(float))[0]
    self_hit = self_distance(fitted,faces)[0]
    shape = shape_stats(fitted,args["skin"],faces)
    assert min(margin,self_hit)>=.001 and shape["projectedMin"]>=.20 and after["mm"]["p95"]<=5
    independent = dict(raw=before["mm"]["p95"]*.001, rms=after["rmsMm"]*.001,
                       p95=after["mm"]["p95"]*.001,maximum=after["mm"]["max"]*.001,
                       area=shape["projectedMin"],budget=after["relativeMm"]["max"]*.001,
                       body=margin,self=self_hit)
    for key,value in independent.items():
        assert abs(value-native[key])<1.e-9,(key,value,native[key])
    report = dict(sample=path.name,take=take,trial=sha256(binary.read_bytes()).hexdigest(),
                  native=native,maxLinearDifferenceMm=1000*max_delta,before=before,after=after,
                  independent=independent)
    with (out/"report.json").open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
    print(take["pose"],out.name,"mm",*[round(v*1000,7) for v in (max_delta,margin,self_hit)],
          "iterations",int(native["iterations"]),int(native["steps"]),
          "p95 and elbow",*[round(after[r]["p95"],5) for r in ["mm","elbowMm"]],
          "seconds",round(native["seconds"],2),flush=True)


if __name__=="__main__":
    for value in sys.argv[2:]:
        run(Path(sys.argv[1]),Path(value))
