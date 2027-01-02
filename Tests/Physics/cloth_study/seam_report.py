"""Export auditable summaries. Never compare offsets or vertex numbers between resolutions."""
import argparse
from pathlib import Path

from force_audit import resistance_from_log
from seam_metrics import (assess, check_panel, export, keep, load, norm, read,
                          thread_records)


def settings(run, scene):
    requested = scene.get("resistance", 1.e8)
    return dict(substeps=scene["substeps"], requested=requested,
                kappa=resistance_from_log(run/"probe.log", requested))


def report_marks(root, out):
    summaries, threads, steps, ranges, balance, progress = [], [], [], [], [], []
    control = read(root/"mark16")
    for run in sorted(root.iterdir()):
        if not (run/"result/summary.json").is_file():
            continue
        case = run.name
        bundle = read(run)
        s, p, stats, x = bundle
        summary, details, by_frame = assess(case, bundle)
        summary.update(settings(run, s))
        for interval in p["segments"]:
            ranges.append(dict(case=case, **interval))
        for side in ["A","B"]:
            for v,u,r in zip(p[side.lower()],p["original"+side],p["progress"+side]):
                progress.append(dict(case=case,side=side,point=v,arc=u,progress=r))
        if case in ("joint", "swapped"):
            keep(p["links"] == control[1]["links"],"Changed mirrored constraints")
            summary["singleMaxMm"] = norm(x-control[-1]).max()
        summary.update(joint=s["joint"],sub=s["substeps"],input=p.get("jointInput",""))
        i, j = s["marks"][0] if s["marks"] else (2,s["secondVertex"]+2)
        final = (p["releaseFrame"] or s["frames"])*s["substeps"]
        summary.update(nominatedMm=norm(x[final,i]-x[final,j]), nominatedLastMm=norm(x[-1,i]-x[-1,j]))
        summaries.append(summary)
        threads.extend(details)
        steps.extend(by_frame)
        balance.append(check_panel(run,bundle))
    out.mkdir(parents=True)
    for name,rows in [("metrics",summaries),("links",threads),("frames",steps),
                      ("marks",ranges),("progress",progress),("balance",balance)]:
        export(out/("254-"+name+".csv"),rows)


def report_density(root, out, fine):
    summaries, equal, steps, constraints = [], [], [], []
    groups = sorted({x.name.rsplit("-",1)[0] for x in root.iterdir() if (x/"scene.json").exists()})
    for group in groups:
        ref_path = root/(group+"-dense")
        ref = read(ref_path) if (ref_path/"result/summary.json").exists() else None
        standard = None
        for method in ["base","A","B","split","scatter","dense"]:
            key = group+"-"+method
            folder = root/key
            if not (folder/"result/preview.json").exists():
                equal.append(dict(case=key, resolution=fine, complete=0, name=method))
                continue
            s = load(folder/"scene.json")
            p = load(folder/"result/preview.json")
            records = thread_records(s,p)
            if standard is None:
                standard = records
                constraints.extend(dict(group=group,resolution=fine,**v) for v in records)
            keep(standard == records, "Thread correspondence changed in "+key)
            ready = (folder/"result/summary.json").exists()
            values = dict(case=key,resolution=fine,complete=int(ready),sameThreads=int(standard == records),
                          name=method,mirror=s["mirror"],zip=s["zipFrames"],bend=s["bending"],
                          length=int(group.split("-")[0]))
            for name,panel in zip(["A","B"],s["panels"]):
                values.update({name+"added":len(panel["mid"]),name+"removed":panel["removed"],
                               name+"widthMm":panel["widthMm"]})
            equal.append(values)
            if ready or (folder/"result/steps.csv").exists():
                values.update(settings(folder,s))
            if not ready:
                continue
            metrics, links, frames = assess(key,read(folder),ref)
            summaries.append({**values, **metrics})
            steps.extend(dict(resolution=fine,**f) for f in frames)
    out.mkdir(parents=True)
    for name,rows in [("metrics",summaries),("checks",equal),("frames",steps),("threads",constraints)]:
        export(out/("255-x{}-{}.csv".format(fine,name)),rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("out",type=Path)
    cli.add_argument("--resolution",type=int,choices=(1,2))
    opt = cli.parse_args()
    if opt.resolution is None:
        report_marks(opt.root,opt.out)
    else:
        report_density(opt.root,opt.out,opt.resolution)
