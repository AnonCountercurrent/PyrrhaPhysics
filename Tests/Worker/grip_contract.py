"""Read only complete, authenticated inputs. Never synthesize contact samples."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

worker, generator, project = sys.argv[1:]


def build(folder, width=2, length=3, sub=2, body=1):
    subprocess.run([generator, str(folder), str(width), str(length), str(sub), str(body)], check=True)
    manifest = folder/"result.json"
    doc = json.loads(manifest.read_bytes())
    return dict(schemaVersion=1, manifestSha256=sha256(manifest.read_bytes()).hexdigest(),
                clothId=doc["clothId"], outputHash=doc["outputHash"], topologyHash=doc["topologyHash"],
                channel="hand", body="floor" if body else "", first=-2, last=length-2,
                vertex=1, bandMm=.5, detailOnly=False)


def call(folder, req, code=0, cancel=None, **fields):
    args = [worker, "grip", "--input", str(folder/"result.json")]
    if cancel:
        args += ["--cancel-file", str(cancel)]
    payload = json.dumps(dict(req, **fields)).encode()
    p = subprocess.run(args, input=payload, stdout=subprocess.PIPE, timeout=15)
    assert p.returncode == code, p.stdout[:500]
    report = json.loads(p.stdout.splitlines()[-1])
    assert report["phase"] == ("complete", "failed", "cancelled")[code]
    if code:
        assert "points" not in report and "timeline" not in report
    return report


def contract(base):
    folder = base/"grip"
    req = build(folder)
    files = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    report = call(folder, req)
    assert report["stride"] == 1 and report["substeps"] == 2
    assert report["fullSamples"] == 5 and report["activeSamples"] == 6
    assert report["pointCount"] == 3 and [p["vertex"] for p in report["points"]] == [1, 2, 3]
    peak = report["points"][0]["full"]
    assert peak["step"] == 3 and abs(peak["mm"]-3) < 1.e-5
    rows = report["timeline"]
    assert len(rows) == 7 and [r["step"] for r in rows if "contact" in r] == [0, 2, 4, 6]
    assert rows[0]["nearCount"] == 3 and "pathMm" not in rows[0]["contact"]
    assert rows[2]["contact"]["pathMm"] == 0 and rows[3]["combined"]["channels"] == 2
    assert abs(rows[3]["combined"]["deltaMm"][0]-1.5) < 1.e-5
    assert "errorMm" not in rows[-1] and rows[-1]["combined"]["channels"] == 1
    detail = call(folder, req, vertex=3, detailOnly=True)
    assert detail["pointCount"] == 3 and detail["points"] == [report["points"][-1]]
    assert all("nearCount" not in r for r in detail["timeline"])
    assert call(folder, req, first=1)["points"][0]["active"] is None
    weak = call(folder, req, last=-2)
    assert weak["points"][0]["full"] is None and weak["points"][0]["active"]["step"] == 0
    for alteration in (dict(channel="a"), dict(first=-3), dict(last=5), dict(apply="never"),
                       dict(first=False), dict(body="unknown"), dict(outputHash="a"*64),
                       dict(vertex=0, detailOnly=True), dict(manifestSha256="a"*64), dict(bandMm=-1)):
        call(folder, req, 1, **alteration)
    stop = base/"cancel"
    stop.touch()
    call(folder, req, 2, stop)
    assert files == {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    for name in ("input/targets.bin", "input/driveWeights.bin", "output/positions.bin",
                 "output/contact.bin", "output/substeps.bin"):
        path = folder/name
        raw = files[path]
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        call(folder, req, 1)
        path.write_bytes(raw)
    contact = folder/"output/contact.bin"
    contact.rename(folder/"removed.bin")
    missing = call(folder, req)
    assert missing["surface"] == "missing" and missing["surfaceSamples"] == 0
    assert all("contact" not in r for r in missing["timeline"])
    assert missing["points"][0]["full"] == peak
    (folder/"removed.bin").rename(contact)
    assert report == call(folder, req)
    other = base/"cloth"
    standalone = build(other, sub=1, body=0)
    assert call(other, standalone)["surface"] == "unselected"
    length = base/"long"
    limit = build(length, length=4096, sub=1, body=0)
    call(length, limit, 1)
    assert len(call(length, limit, last=4093)["timeline"]) == 4096


target = Path(project)/"data" if project else None
if target:
    target.mkdir(exist_ok=True, parents=True)
with tempfile.TemporaryDirectory(dir=str(target) if target else None) as tmp:
    contract(Path(tmp))
