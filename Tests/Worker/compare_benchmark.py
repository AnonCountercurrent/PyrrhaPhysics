"""Cross-check every displayed sample against float64 NumPy displacements."""
import argparse
import ctypes
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

import numpy as np


def measure(review, manifest, request):
    class Counters(ctypes.Structure):
        _fields_ = [("size",ctypes.c_ulong), ("faults",ctypes.c_ulong),
                    ("peak",ctypes.c_size_t), ("rest",ctypes.c_size_t*7)]
    info = Counters()
    info.size = ctypes.sizeof(info)
    start = time.perf_counter()
    with subprocess.Popen([str(review),"compare","--input",str(manifest)],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
        result, _ = p.communicate(input=json.dumps(request).encode(), timeout=300)
        seconds = time.perf_counter()-start
        assert not p.returncode, result[-600:]
        if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(int(p._handle)),
                                                       ctypes.byref(info),info.size):
            raise ctypes.WinError()
    return seconds, info.peak/1048576, [json.loads(s) for s in result.splitlines()]


def pair(root,review,names,threshold):
    assert all(re.fullmatch("[0-9a-f]{32}",n) for n in names)
    a,b = [root/"cache/pyrrha"/name/"result.json" for name in names]
    x,y = [json.loads(m.read_bytes()) for m in (a,b)]
    request = dict(schemaVersion=1, jobId=x["jobId"], otherJobId=y["jobId"], clothId=x["clothId"],
                   thresholdMm=threshold, manifestSha256=sha256(a.read_bytes()).hexdigest(),
                   otherManifestSha256=sha256(b.read_bytes()).hexdigest())
    elapsed,peak,events = measure(review,a,request)
    final = events[-1]
    assert final["phase"] == "complete"
    def stream(manifest,doc):
        assert doc["positions"]["path"] == "output/positions.bin"
        return np.memmap(manifest.parent/"output/positions.bin","<f4","r",shape=tuple(doc["positions"]["shape"]))
    left,right = stream(a,x), stream(b,y)
    rows = np.array([r for e in events if e["phase"]=="comparing" for r in e["rows"]])
    start, end = max(x["startFrame"],y["startFrame"]), min(x["endFrame"],y["endFrame"])
    assert (start,end) == (final["startFrame"],final["endFrame"]) and len(rows) == end-start+1
    error = 0.
    for k,frame in enumerate(range(start,end+1)):
        delta = left[frame-x["startFrame"]].astype(float)-right[frame-y["startFrame"]]
        mm = np.linalg.norm(delta,axis=1)*1000
        expected = np.array([mm.max(),mm.argmax(),np.percentile(mm,95),np.sqrt((mm**2).mean()),(mm>threshold).sum()])
        error = max(error,float(abs(expected-rows[k]).max()))
        assert error < 1.e-8, (frame,error,expected,rows[k])
    i = rows[:,0].argmax()
    hits = np.flatnonzero(rows[:,4])
    assert final["worst"] == dict(frame=start+i, vertex=rows[i,1], mm=rows[i,0])
    assert final["framesOver"] == len(hits) and final["firstOver"] == (start+hits[0] if len(hits) else None)
    print(names, len(rows), final["vertices"], round(elapsed,4), round(peak,2), error,flush=True)
    return dict(report=final, peakMiB=peak, seconds=elapsed, maximumErrorMm=error, frames=len(rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("review", type=Path)
    p.add_argument("--pair", required=True, nargs=2, action="append")
    p.add_argument("--threshold", type=float, default=1.)
    a = p.parse_args()
    assert __debug__ and (a.project/"workspace.mel").is_file()
    result = dict(worker=sha256(a.review.read_bytes()).hexdigest(),
                  comparisons=[pair(a.project,a.review,names,a.threshold) for names in a.pair])
    assert sha256(a.review.read_bytes()).hexdigest() == result["worker"]
    folder = a.project/"data"/("compare-test-"+uuid4().hex[:10])
    folder.mkdir()
    raw = (json.dumps(result,indent=2,allow_nan=False)+"\n").encode()
    with (folder/"checked.json").open("xb") as stream:
        stream.write(raw)
    print(folder.name,sha256(raw).hexdigest())
