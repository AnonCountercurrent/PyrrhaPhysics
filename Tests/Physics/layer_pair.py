"""CPU contract and independent CUDA comparison with a manual combined input."""
import argparse
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
from uuid import uuid4

from layer_run import distance, execute, read, stamp


def run(core,root,gpu):
    subprocess.run([str(core),str(root/"contracts")],check=True,timeout=100)
    if not gpu:
        return
    generator,worker,runtime = gpu
    folder = root/"cache"/"pyrrha"
    folder.mkdir(parents=True)
    merged = subprocess.check_output([str(generator),"pair",str(folder)],timeout=90).decode().strip()
    assert merged==read(folder/"coupled"/"job.json")["inputHash"]
    report = dict(schema=1,worker=stamp(worker),core=stamp(core),merged=merged,cases={})
    samples = {}
    for name in ("press","coupled"):
        job = folder/name
        execute(job,worker,runtime)
        subprocess.run([str(generator),"verify",str(job)],check=True,timeout=90)
        result = read(job/"result.json")
        data = job/"output"/"positions.bin"
        assert stamp(data)==result["outputHash"]
        samples[name] = list(struct.iter_unpack("<3f",data.read_bytes()))
        assert len(samples[name])==217*130
        report["cases"][name]=dict(inputHash=result["inputHash"],outputHash=result["outputHash"],
                                   job=stamp(job/"job.json"),result=stamp(job/"result.json"))
    errors = [distance(a,b)*1000 for a,b in zip(samples["press"],samples["coupled"])]
    assert all(math.isfinite(d) for d in errors)
    assert max(errors)<.01
    report["peakMm"] = max(errors)
    report["p95Mm"] = sorted(errors)[int(.95*len(errors))]
    assert stamp(worker)==report["worker"]
    with (root/"pair.json").open("x") as stream:
        json.dump(report,stream,allow_nan=False,indent=2)
    print("manual versus coupled mm",report["peakMm"],report["p95Mm"])
    print(root.name,stamp(root/"pair.json"))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("core",type=Path)
    parser.add_argument("project",type=Path)
    parser.add_argument("--gpu",nargs=3,type=Path)
    parser.add_argument("--keep",action="store_true")
    opt = parser.parse_args()
    base = opt.project/"data" if (opt.project/"workspace.mel").is_file() else None
    if opt.keep:
        assert base and opt.gpu
        root = base/("layer-pair-"+uuid4().hex[:8])
        root.mkdir()
        print(root.name,flush=True)
        run(opt.core,root,opt.gpu)
    else:
        with tempfile.TemporaryDirectory(prefix="Pyrrha-pair-",dir=base) as tmp:
            run(opt.core,Path(tmp),opt.gpu)
