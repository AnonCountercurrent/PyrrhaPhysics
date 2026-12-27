"""Exercise failure diagnostics without a GPU, renderer, or published output."""
from hashlib import sha256
import csv
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


fixture, review, project = sys.argv[1:]


def inspect(folder, code=0, cancel=None):
    args = [review,"contact-failure","--input",str(folder/"job.json")]
    if cancel:
        args.extend(("--cancel-file",str(cancel)))
    p = subprocess.run(args,capture_output=True,timeout=15)
    rows = [json.loads(line) for line in p.stdout.splitlines()]
    assert p.returncode==code and rows, (args,p.stdout,p.stderr,p.returncode)
    assert rows[-1]["phase"]==["complete","failed","cancelled"][code],rows
    assert all("failure" not in r for r in (rows if code else rows[:-1]))
    if code:
        return
    raw = (folder/"contact-failure.bin").read_bytes()
    magic,n,k = struct.unpack_from("<8sII",raw,0)
    assert magic==b"PYRFAIL1" and n==3 and len(raw)==16+k+6*12*5+64
    assert sha256(raw[:-64]).hexdigest()==rows[-1]["recordSha256"]==raw[-64:].decode()
    r = rows[-1]["failure"]
    assert json.loads(raw[16:16+k])==r and r["jobId"]==folder.name
    assert r["frame"]==-1.25 and r["failedIndex"]==1 and r["substeps"]==4
    assert r["trackingLimitMm"]==.5 and r["toleranceMm"]==.001
    assert [c["id"] for c in r["colliders"]]==["A","B"]
    assert [c["failed"] for c in r["colliders"]]==[False,True]
    assert not (folder/"contact-failure.part").exists() and not (folder/"result.json").exists()
    return r,r["colliders"][1]


def section(folder, body, expected, cancel=None):
    args = [review, "contact-section", "--input", str(folder/"job.json")]
    if cancel:
        args.extend(("--cancel-file", str(cancel)))
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    p = subprocess.run(args, input=content, capture_output=True, timeout=15)
    rows = [json.loads(line) for line in p.stdout.splitlines()]
    assert p.returncode == expected and rows, (args, p.stdout[-500:], p.returncode)
    assert rows[-1]["phase"] == ["complete", "failed", "cancelled"][expected]
    if expected:
        assert all("failure" not in r and "section" not in r for r in rows)
        return
    assert [r["phase"] for r in rows] == ["verifying", "sectioning", "complete"]
    assert rows[-1]["recordSha256"] == body["recordSha256"]
    s = rows[-1]["section"]
    assert s["options"] == body
    assert [(r["id"], r["type"]) for r in s["surfaces"]] == [
        ("test-cloth", "cloth"), ("A", "target"), ("A", "proxy"), ("B", "target"), ("B", "proxy")]
    distance = sum((a-b)**2 for a, b in zip(s["firstM"], s["secondM"]))**.5*1000
    assert abs(distance - s["distanceMm"]) < 1.e-7 and s["radiusMm"] >= distance/2
    assert all(len(line) == 6 and max(map(abs, line[2:])) <= s["radiusMm"]
               for surface in s["surfaces"] for line in surface["lines"])
    return rows[-1]


def section_checks(root):
    options = dict(schemaVersion=1, mode="target", colliderId="B", angleDegrees=0, radiusMm=8)
    for label in ("target", "proxy", "tracking", "both"):
        folder = root / label
        record = (folder / "contact-failure.bin").read_bytes()
        job = json.loads((folder / "job.json").read_bytes())
        options.update(jobId=job["jobId"], inputHash=job["inputHash"], recordSha256=record[-64:].decode())
        for mode in ("target", "proxy", "tracking"):
            params = dict(options, mode=mode, angleDegrees=90)
            item = section(folder, params, 0)
            pair = item["failure"]["colliders"][1]
            expected = pair["trackingMm"] if mode == "tracking" else pair[mode]["distanceMm"]
            assert item["section"]["distanceMm"] == expected
            assert item == section(folder, params, 0)
        assert (folder / "contact-failure.bin").read_bytes() == record
    assert section(folder, dict(options, colliderId="A", mode="tracking"), 0)["section"]["distanceMm"] == 0
    section(folder, options, 2, root / "cancel" / "cancel.request")
    for name, value in (("jobId","copy"),("inputHash","x"),("recordSha256","0"*64),("angleDegrees",180),
                        ("angleDegrees",2.5),("mode","other"),("colliderId","C"),("radiusMm",.009),
                        ("radiusMm",10001),("schemaVersion",True),("extra",1)):
        section(folder, dict(options, **{name:value}), 1)
    for invalid in (b"{}", b" "*4097, b"[]", b"null",
                    b'{"mode":"target",' + json.dumps(options).encode()[1:]):
        section(folder, invalid, 1)
    section(root / "copy", options, 1)
    assert not (folder / "result.json").exists()


def gap_checks(root):
    folder = root/"gap"
    report, _ = inspect(folder)
    binary = folder/"contact-failure.bin"
    raw = binary.read_bytes()
    query = dict(schemaVersion=1,recordSha256=raw[-64:].decode(),jobId=folder.name,
                 inputHash=report["inputHash"],colliderId="A",otherColliderId="B")

    def run(options, code=0, stop=False, where=folder):
        data = options if isinstance(options,bytes) else json.dumps(options).encode()
        args = [review,"contact-gap","--input",str(where/"job.json")]
        if stop:
            args.extend(("--cancel-file",str(root/"cancel"/"cancel.request")))
        p = subprocess.run(args,input=data,capture_output=True,timeout=20)
        rows = [json.loads(line) for line in p.stdout.splitlines()]
        assert p.returncode==code and rows, p.stdout[-500:]
        assert rows[-1]["phase"]==["complete","failed","cancelled"][code]
        assert all("gap" not in r and "failure" not in r for r in (rows if code else rows[:-1]))
        if code:
            return
        assert [r["phase"] for r in rows]==["verifying","measuring","complete"]
        event = rows[-1]
        assert event["recordSha256"]==options["recordSha256"] and event["failure"]==report
        gap = event["gap"]
        assert gap["options"]==options and gap["selfContact"] is False
        for side in ("target","proxy"):
            r = gap[side]
            assert r["state"]=="measured" and len(r["hits"])==1 and r["selected"]==[0]
            assert abs(r["spanMm"]-250)<.001 and abs(r["requiredMm"]-1.998)<1.e-8
            assert abs(r["spanMm"]-r["requiredMm"]-r["slackMm"])<1.e-7
            h, = r["hits"]
            assert abs(h["distanceMm"]-(200 if options["colliderId"]=="A" else 50))<.001
            assert abs(sum(h["barycentric"])-1.)<1.e-8 and min(h["barycentric"])>0
        return gap

    result = run(query)
    assert run(query)==result
    reverse = run(dict(query,colliderId="B",otherColliderId="A"))
    for side in ("target","proxy"):
        assert reverse[side]["secondM"]==result[side]["firstM"]
        assert reverse[side]["hits"][0]["sign"]==-result[side]["hits"][0]["sign"]
    run(query,2,True)
    for name,v in (("otherColliderId","A"),("otherColliderId","Z"),("colliderId",0),("jobId","copy"),
                   ("inputHash","wrong"),("recordSha256","0"*64),("extra","A"),("schemaVersion",True)):
        run(dict(query,**{name:v}),1)
    text = json.dumps(query).encode()
    for raw_query in (b"",b"{}",b" "*4097,b"[]",text+b"\0x",b'{"colliderId":"A",'+text[1:]):
        run(raw_query,1)
    run(query,1,where=root/"copy")
    try:
        binary.write_bytes(raw[:-1]+b"!")
        run(query,1)
    finally:
        binary.write_bytes(raw)
    assert not (folder/"result.json").exists() and binary.read_bytes()==raw


def replace(file,raw,folder):
    old = file.read_bytes()
    try:
        file.write_bytes(raw)
        inspect(folder,1)
    finally:
        file.write_bytes(old)


def test(root):
    subprocess.run([fixture,str(root)],check=True,timeout=30)
    for mode, accepted in (("overlap",6), ("early",1)):
        for report in ("steps", "drives", "contact"):
            with (root / mode / (report+".csv")).open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            count = accepted + int(mode=="early" and report=="contact")
            assert [int(row["step"]) for row in rows] == list(range(1,count+1))
            if report=="drives":
                assert all(float(row["max_error_m"])==0 for row in rows)
    section_checks(root)
    gap_checks(root)
    r,c = inspect(root/"target")
    assert r["reason"]=="clearance" and c["target"]["clothFace"]==0 and c["proxy"]["clothFace"]==1
    assert c["proxy"]["marginMm"]>0>c["target"]["marginMm"]
    r,c = inspect(root/"proxy")
    assert r["reason"]=="clearance" and c["target"]["marginMm"]>0>c["proxy"]["marginMm"]
    for mode in ("both","tracking"):
        r,c = inspect(root/mode)
        assert r["reason"]=="tracking" and c["trackingMm"]>.5
    for mode in ("blocked","cancel","safe","stale","replay"):
        inspect(root/mode,1)
    folder = root/"target"
    inspect(folder,2,root/"cancel"/"cancel.request")
    report = folder/"contact-failure.bin"
    status = folder/"status.json"
    raw = report.read_bytes()
    for variant in (raw[:-1],raw+b"x",b"",raw[:-64]+b"0"*64,
                    (root/"copy"/"contact-failure.bin").read_bytes()):
        replace(report,variant,folder)
    size = struct.unpack_from("<I",raw,12)[0]
    for offset in (0,8,12,16,16+size+72,16+size+72*3,16+size+72*4+8):
        variant = bytearray(raw[:-64])
        variant[offset]^=1
        replace(report,variant+sha256(variant).hexdigest().encode(),folder)
    for k,v in (("phase","complete"),("message","fake"),("completed",2),("total",4)):
        doc = json.loads(status.read_bytes())
        doc[k] = v
        replace(status,json.dumps(doc).encode(),folder)
    motion = folder/"input"/"motion.bin"
    replace(motion,motion.read_bytes()[:-4],folder)
    cancel = folder/"result.json"
    cancel.write_bytes(b"{}")
    inspect(folder,1)


base = Path(project)/"data" if project else None
with tempfile.TemporaryDirectory(prefix="Pressure 诊断 ",dir=base) as name:
    test(Path(name))
