"""Versioned physical parameters, strict parsing, fingerprints and real worker output."""
import argparse
import csv
import hashlib
from copy import deepcopy
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile


def read(path):
    return json.loads(path.read_bytes())


def validate_inputs(core, root):
    docs = {p.parent.name: read(p) for p in root.glob("*/job.json")}
    assert set(docs)=={"zero","shelf","through","earth","half","slick","rough","legacy","rough_mas",
                       "shelf_mas","contact","balanced","balanced_mas","balanced_v1","separate","moving",
                       "ordinary","mixed","predicted_shelf","predicted_rough_mas","predicted_balanced_mas"}
    assert len(set(d["inputHash"] for d in docs.values())) == len(docs)
    for name, doc in docs.items():
        config = doc["physics"]
        if name=="legacy":
            assert doc["schemaVersion"]==3 and "solver" not in config
            assert "selfContact" not in config and "friction" not in config["colliders"][0]
            continue
        prediction = name.startswith("predicted_")
        if prediction:
            name = name[len("predicted_"):]
        mas = name.endswith("_mas")
        if mas:
            name = name[:-4]
        if name in ("contact","balanced","balanced_v1"):
            assert doc["schemaVersion"] == 8
            assert config["initialization"] == {"contact":"contact-only","balanced":"sag-free-v2",
                                                "balanced_v1":"sag-free-v1"}[name]
        else:
            assert doc["schemaVersion"] == (6 if mas else 5)
            assert "initialization" not in config
        expected = dict(integrator="bdf1", linearRelativeTolerance=1e-7, velocityTolerance=0.005)
        if doc["schemaVersion"]==8:
            expected["animatedColliderStrainRate"] = 0.
            expected["newtonLimit"] = 320
        if mas:
            expected["femPreconditioner"] = "mas"
        if prediction:
            expected["velocityPrediction"] = True
        assert config["solver"] == expected
        assert config["selfContact"] == (name not in ("through", "separate"))
        assert config["gravityY"] == {"zero":0, "half":-4.905}.get(name,-9.81)
        motion = name in ("ordinary","mixed","slick","rough","moving","shelf","through","separate","contact","balanced","balanced_v1")
        driven = name in ("ordinary","mixed","slick","rough","moving","earth","half")
        assert ("motion" in doc)==motion and ("driveStreams" in doc)==driven
        if motion:
            assert len(config["colliders"]) == (2 if name=="mixed" else 1)
            if name=="mixed":
                remote = config["colliders"][1]
                assert remote["selfContact"] is False and remote["friction"] == 0
            body = config["colliders"][0]
            assert body["friction"] == {"slick":0,"rough":0.7,"moving":0.7}.get(name,0.35)
            if name in ("moving", "separate"):
                assert body["selfContact"] is False
            else:
                assert "selfContact" not in body
    # Keep all binary streams intact. Some changes are valid in isolation
    # but must fail verification against the original input fingerprint.
    path = root/"predicted_rough_mas"/"job.json"
    saved = path.read_bytes()
    for value in (None, False, 1, "true", "absent"):
        bad = deepcopy(docs["predicted_rough_mas"])
        solver = bad["physics"]["solver"]
        if value == "absent":
            del solver["velocityPrediction"]
        else:
            solver["velocityPrediction"] = value
        path.write_text(json.dumps(bad))
        process = subprocess.run([core, "read", str(path)], capture_output=True)
        assert process.returncode == 1
        expected = b"checksum mismatch" if value == "absent" else b"velocityPrediction"
        assert expected.lower() in process.stderr.lower(), process.stderr
    path.write_bytes(saved)
    for value in (None, False, 0, 100, 319, 320, 320., 321, "320"):
        bad = deepcopy(docs["predicted_rough_mas"])
        bad["physics"]["solver"]["newtonLimit"] = value
        path.write_text(json.dumps(bad))
        process = subprocess.run([core, "read", str(path)], capture_output=True)
        assert process.returncode == 1
        # Only the integer 320 should pass parsing and invalidate the fingerprint.
        assert (b"checksum mismatch" in process.stderr.lower()) == (type(value) is int and value == 320), process.stderr
    path.write_bytes(saved)
    path = root/"balanced"/"job.json"
    saved = path.read_bytes()
    for version, mode in ((8,"contact-only"), (8,"sag-free-v1"), (8,"other"), (8,None),
                          (5,"sag-free-v2"), (7,None)):
        bad = deepcopy(docs["balanced"])
        bad["schemaVersion"] = version
        if mode:
            bad["physics"]["initialization"] = mode
        else:
            del bad["physics"]["initialization"]
        path.write_text(json.dumps(bad))
        process = subprocess.run([core,"read",str(path)],capture_output=True)
        assert process.returncode == 1, (version,mode)
        if mode in ("contact-only","sag-free-v1"):
            assert b"checksum mismatch" in process.stderr.lower()
    for value in (None,100,False):
        bad = deepcopy(docs["balanced"])
        solver = bad["physics"]["solver"]
        if value is None:
            del solver["animatedColliderStrainRate"]
        else:
            solver["animatedColliderStrainRate"] = value
        path.write_text(json.dumps(bad))
        assert subprocess.run([core,"read",str(path)],capture_output=True).returncode == 1
    path.write_bytes(saved)
    path = root/"rough"/"job.json"
    saved = path.read_bytes()
    for key in ("friction","negative","missing","text","gravity","gravity_bool","self","integer",
                "integrator","pcg","missing_tol","additional","older","newer","missing_collider",
                "no_motion","no_drive","collider_self","collider_int","collider_default"):
        bad = deepcopy(docs["rough"])
        p = bad["physics"]
        c = p["colliders"][0]
        if key=="friction":
            c["friction"] = 0.6
        elif key=="negative":
            c["friction"] = -0.1
        elif key=="text":
            c["friction"] = "0.7"
        elif key=="missing":
            del c["friction"]
        elif key=="gravity":
            p["gravityY"] = -9.0
        elif key=="gravity_bool":
            p["gravityY"] = True
        elif key=="self":
            p["selfContact"] = False
        elif key=="collider_self":
            c["selfContact"] = False
        elif key=="collider_int":
            c["selfContact"] = 0
        elif key=="collider_default":
            c["selfContact"] = True
        elif key=="integer":
            p["selfContact"] = 1
        elif key=="integrator":
            p["solver"]["integrator"] = "bdf2"
        elif key=="pcg":
            p["solver"]["linearRelativeTolerance"] = 1e-3
        elif key=="missing_tol":
            del p["solver"]["velocityTolerance"]
        elif key=="additional":
            p["unsupported"] = 3
        elif key=="older":
            bad["schemaVersion"] = 4
        elif key=="newer":
            bad["schemaVersion"] = 6
        elif key=="missing_collider":
            del p["colliders"]
        elif key=="no_motion":
            del bad["motion"]
        else:
            del bad["driveStreams"]
        path.write_text(json.dumps(bad))
        process = subprocess.run([core,"read",str(path)],capture_output=True)
        assert process.returncode==1, key
        if key in ("friction","gravity","self","collider_self"):
            assert b"checksum mismatch" in process.stderr.lower(), (key,process.stderr)
    path.write_bytes(saved)
    subprocess.run([core,"read",str(path)],check=True)
    path = root/"rough_mas"/"job.json"
    saved = path.read_bytes()
    for mode in ("missing","unknown","diag","integer","version","downgrade","hash"):
        bad = deepcopy(docs["rough_mas"])
        method = bad["physics"]["solver"]
        if mode == "missing":
            del method["femPreconditioner"]
        elif mode == "version":
            bad["schemaVersion"] = 7
        elif mode == "downgrade":
            bad["schemaVersion"] = 5
        elif mode == "hash":
            bad["inputHash"] = docs["rough"]["inputHash"]
        else:
            method["femPreconditioner"] = 1 if mode=="integer" else mode
        path.write_text(json.dumps(bad))
        process = subprocess.run([core,"read",str(path)],capture_output=True)
        assert process.returncode==1, mode
        if mode=="hash":
            assert b"checksum mismatch" in process.stderr.lower()
    path.write_bytes(saved)
    subprocess.run([core,"read",str(path)],check=True)


def run_worker(args, root):
    env = os.environ.copy()
    toolkit = Path(env.get("CUDA_PATH", ""))/"bin"
    env["PATH"] = os.pathsep.join([str(args.sdk/"Release/bin"),
        str(args.sdk/"vcpkg_installed/x64-windows/bin"),str(toolkit/"x64"),str(toolkit),env["PATH"]])
    values = {}
    cache = (args.sdk/"CMakeCache.txt").read_text(encoding="utf-8")
    stock = "PYRRHA_STOCK_CUDA:BOOL=ON" in cache or "CMAKE_PROJECT_uipc_INCLUDE:" not in cache
    for job in sorted(root.glob("*/job.json")):
        directory = job.parent
        log = directory/"engine.log"
        with log.open("xb") as stream:
            code = subprocess.call([str(args.worker),"run","--job",str(job)],env=env,
                                   stdout=stream,stderr=subprocess.STDOUT,timeout=60)
        if stock and directory.name.startswith("predicted_"):
            assert code and not (directory/"result.json").exists()
            continue
        if code:
            raise RuntimeError(directory.name+" "+log.read_bytes()[-1200:].decode("utf-8","replace"))
        result = directory/"result.json"
        capture, doc = read(job),read(result)
        for field in ("physics","schemaVersion","inputHash","clothId","jobId","topologyHash"):
            assert doc[field] == capture[field]
        assert ("contactSurfaces" in doc) == ("motion" in capture)
        systems = read(directory/"engine/systems.json")["sim_systems"]
        active = [entry["name"].split("::")[-1] for entry in systems if "Preconditioner" in entry["name"]]
        expected = "FEMMASPreconditioner" if directory.name.endswith("_mas") else "FEMDiagPreconditioner"
        assert active == [expected], active
        predicted = any(entry["name"].endswith("::PyrrhaVelocityPrediction") for entry in systems)
        assert predicted == directory.name.startswith("predicted_"), directory.name
        (directory/"input").rename(directory/"archived")
        subprocess.run([args.core,"verify",str(result)],check=True)
        data = (directory/"output/positions.bin").read_bytes()
        width = doc["vertexCount"]*12
        assert len(data)==17*width
        if doc["schemaVersion"] == 8:
            with (directory/"startup.csv").open(newline="") as table:
                rows = list(csv.DictReader(table))
            assert len(rows) == capture["physics"]["substeps"]
            assert max(float(row["free_max_m"]) for row in rows) < .0005
            if capture["physics"]["initialization"] in ("sag-free-v1","sag-free-v2"):
                report = read(directory/"sag-free.json")
                assert report["inputHash"] == capture["inputHash"]
                assert report["topologyHash"] == capture["topologyHash"]
                state = (directory/"sag-free.bin").read_bytes()
                assert hashlib.sha256(state).hexdigest() == report["stateHash"]
                assert report["support_normals"] > 0 and report["fixed_vertices"] == 0
            else:
                assert not (directory/"sag-free.bin").exists()

        def mean(t, axis):
            return sum(struct.unpack_from("<f",data,t*width+i*12+4*axis)[0] for i in range(36))/36

        values[directory.name] = (mean(16,0)-mean(0,0),mean(16,1))
        print(directory.name,values[directory.name])
    assert abs(values["zero"][1]-0.038)<1e-6
    assert abs(values["earth"][1]+0.967)<2e-5
    assert abs(values["half"][1]+0.4765)<2e-5
    for mode in ("shelf","legacy","shelf_mas"):
        assert 0.018999 < values[mode][1] < 0.020
    for name in ("through", "separate"):
        assert 0.000999 < values[name][1] < 0.002
    # Adding a remote frictionless hand must leave the belt's default friction intact.
    assert values["ordinary"][0] > .01
    assert abs(values["mixed"][0]-values["ordinary"][0]) < .0005
    assert 0.045 < values["moving"][0] < 0.061
    assert 0.045 < values["rough_mas"][0] < 0.061
    if not stock:
        assert 0.045 < values["predicted_rough_mas"][0] < 0.061
        assert 0.018999 < values["predicted_shelf"][1] < 0.020
    assert abs(values["slick"][0]) < 0.001 and 0.045 < values["rough"][0] < 0.061


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("core")
    parser.add_argument("project", nargs="?")
    parser.add_argument("--worker",type=Path)
    parser.add_argument("--sdk",type=Path)
    options = parser.parse_args()
    base = Path(options.project)/"data" if options.project else None
    if base:
        base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="Pyrrha schema 5 ", dir=base) as tmp:
        folder = Path(tmp)
        subprocess.run([options.core,"create",tmp],check=True)
        if options.worker:
            run_worker(options,folder)
        else:
            validate_inputs(options.core,folder)
