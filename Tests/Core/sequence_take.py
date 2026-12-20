"""Check portable sequences outside Maya against the DAG and the original shot data."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"Source"/"Python"))
from pyrrha_sequence import Sequence


def error_mm(left, right):
    return float(np.linalg.norm(np.asarray(left).reshape(-1,3)-np.asarray(right).reshape(-1,3),
                                axis=1).max()*1000)


def check(folder):
    project = folder.parents[1]
    take = json.loads((folder/"take.json").read_bytes())
    paths = {k:project/v["path"] for k,v in take["targets"].items()}
    streams = {k:Sequence(p) for k,p in paths.items()}
    main,wrap = streams["simulation"],streams["wrap"]
    n,m = main.mesh.vertex_count,wrap.mesh.vertex_count
    assert main.frames==wrap.frames and main.frames.start==0 and n>m
    assert main.info["source"]==wrap.info["source"]
    for target,path in paths.items():
        assert (path.parent/"mesh.bin").read_bytes()==(folder/(target+"-uv.bin")).read_bytes()

    data = project/"data"/take["checked"]
    inspected = json.loads((data/"contact.json").read_bytes())
    history = np.fromfile(data/"actual.bin","<f8").reshape(len(main.frames),-1,3)
    assert history.shape[1] == m+sum(o["vertices"] for o in inspected["meshes"])
    job = project/"cache/pyrrha"/take["job"]
    published = json.loads((job/"result.json").read_bytes())
    samples = np.memmap(job/"output/positions.bin",dtype="<f4",mode="r",
                        shape=(len(main.frames),n,3))
    assert sha256(samples).hexdigest()==published["outputHash"]==main.info["source"]["outputHash"]
    original = np.memmap(job/"input/samples.bin",dtype="<f4",mode="r",
                         shape=(len(main.frames),n,3))
    actual = np.memmap(folder/"maya.bin",dtype="<f8",mode="r",shape=(len(main.frames)+1,n+m,3))
    results = {}
    for name,target,reference in (("simulation",main,actual[:,:n]),("wrap",wrap,actual[:,n:])):
        pose = target.bind_pose()
        assert pose.info["role"]=="bindInput" and pose.frame==0
        peak = error_mm(pose.world(),reference[0])
        for t in target.frames:
            peak=max(peak,error_mm(target.frame(t).world(),reference[t+1]))
        assert peak<1e-6,(name,peak)
        results[name+"_maya_peak_mm"]=peak
    assert error_mm(main.bind_pose().world(),original[0])<0.001
    assert error_mm(wrap.bind_pose().world(),original[0,m-1::-1])<0.001
    results["cache_peak_mm"] = error_mm(actual[1:,:n],samples)
    assert results["cache_peak_mm"]<0.001
    peak=delta=0
    states=Counter()
    for i,t in enumerate(inspected["order"]):
        frame = wrap.frame(t)
        assert frame.info["contact"]==inspected["reports"][str(t)]["checked"]
        states[frame.info["contact"]["state"]]+=1
        found = frame.world()
        peak = max(peak,error_mm(found,history[i,m:2*m]))
        delta = max(delta,error_mm(found,history[i,:m]))
    assert peak<1e-6 and delta>1
    results.update(inspection_peak_mm=peak,adjustment_peak_mm=delta,states=states,
                   frames=len(main.frames),points=[n,m],uv=[len(main.mesh.uv)//2,len(wrap.mesh.uv)//2])
    with (folder/"verified.json").open("x",encoding="utf8") as report:
        json.dump(results,report,indent=2)
    print(json.dumps(results,indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    check(parser.parse_args().directory.resolve())
