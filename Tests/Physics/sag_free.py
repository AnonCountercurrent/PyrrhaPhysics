"""Cold starts with internal stress. Arrays use metres, little-endian float32 and uint32."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile


def grid(root, name, width, height, point):
    with (root/(name+".xyz")).open("wb") as xyz, (root/(name+".tri")).open("wb") as tri:
        for j in range(height):
            for i in range(width):
                xyz.write(struct.pack("<3f", *point(i, j)))
                if i and j:
                    a = j*width+i
                    b = a-width-1
                    tri.write(struct.pack("<6I", b, a-1, b+1, a, b+1, a-1))


def strip(root, folded=False):
    root.mkdir()
    width, height = (5, 9) if folded else (9, 37)
    grid(root, "cloth", width, height,
         lambda i,j: ((i-width/2)*.008, -.008*j, .004*math.cos(j*.85) if folded else 0))
    with (root/"fixed.u32").open("wb") as fixed:
        for i in range(width * (2 if folded else 1)):
            fixed.write(struct.pack("<I", i))


def layers(root, supported=True):
    """Two independent creased panels within the self-contact activation band."""
    root.mkdir()
    width, height = 9, 15
    grid(root, "cloth", width, height, lambda i,j:
         ((i-4)*.007, -.007*j, .00094*math.sin(i*.835)))
    points = root/"cloth.xyz"
    faces = root/"cloth.tri"
    count = width*height
    second = [struct.pack("<3f", x,y,z+.001491)
              for x,y,z in struct.iter_unpack("<3f",points.read_bytes())]
    points.write_bytes(points.read_bytes()+b"".join(second))
    other = [struct.pack("<I",i+count) for i, in struct.iter_unpack("<I",faces.read_bytes())]
    faces.write_bytes(faces.read_bytes()+b"".join(other))
    pins = list(range(width))
    if supported:
        pins.extend(range(count,count+width))
    (root/"fixed.u32").write_bytes(struct.pack("<{}I".format(len(pins)),*pins))


def analytic(root, angle):
    """A free tip below a fixed horizontal edge, with one optional upper wing."""
    root.mkdir()
    width, height = .042, .036
    half = width/2
    load = .2*width*height*9.81/6
    stiffness = 100000*.001/(1-.3**2)
    # dE/dh = width * stiffness * (h / h0 - 1).
    h0 = height/(1+load*math.cos(angle)/(width*stiffness))
    bend = 12e-5*width/(height+h0)
    a0 = angle + load*height*math.sin(angle)/bend
    for name,h,a in (("cloth",height,angle),("reference",h0,a0)):
        points = [(-half,0,0),(half,0,0),(0,-h*math.cos(a),h*math.sin(a))]
        if angle:
            points.append((0,height,0))
        (root/(name+".xyz")).write_bytes(b"".join(struct.pack("<3f",*p) for p in points))
    faces = (1,0,2,0,1,3) if angle else (1,0,2)
    pins = (0,1,3) if angle else (0,1)
    (root/"cloth.tri").write_bytes(struct.pack("<{}I".format(len(faces)),*faces))
    (root/"fixed.u32").write_bytes(struct.pack("<{}I".format(len(pins)),*pins))


def release_error(dest):
    """Tangential acceleration defect at the free tip, in m/s²."""
    samples = list(struct.iter_unpack("<9f", (dest/"frames.bin").read_bytes()))
    # One frame per step. The grab acts through step 40. The two fixed
    # vertices lie on the X axis. At step 41 only gravity and a radial
    # internal force act on the tip, with no hinge or collision surface.
    p, q, r = samples[38:41]
    y, z = r[-2:]
    ay = (y - 2*q[-2] + p[-2])*900 + 9.81
    az = (z - 2*q[-1] + p[-1])*900
    return abs(y*az - z*ay) / math.hypot(y, z)


def shoulder(root, gap=.00149):
    root.mkdir()
    radius = .060
    def drape(i, j):
        t = (i-36)*math.pi/36
        extra = max(0, abs(t)-math.pi/2)*radius
        a = min(math.pi/2, max(-math.pi/2, t))
        r = radius+gap + .0015*math.cos(j*math.pi/5)*min(1,extra*30) + .10*extra
        return r*math.sin(a), r*math.cos(a)-extra, (j-10)*.005
    def proxy(i, j):
        a = (i-18)*math.pi/36
        return radius*math.sin(a), radius*math.cos(a), (j-6)*.011
    grid(root, "cloth", 73, 21, drape)
    grid(root, "body0", 37, 13, proxy)


def sleeve(root, raised=False, shrink=0.):
    """The same cuff below or above the broadest part of a tapered arm."""
    root.mkdir()
    n = 48
    def radius(y):
        return .046+(.105 if y<0 else -.125)*y
    def rings(name, samples):
        with (root/(name+".xyz")).open("xb") as points:
            for y,r in samples:
                for i in range(n):
                    a = 2*math.pi*i/n
                    points.write(struct.pack("<3f",r*math.sin(a),y,r*math.cos(a)))
        if name=="reference":
            return
        with (root/(name+".tri")).open("xb") as faces:
            for j in range(len(samples)-1):
                for i in range(n):
                    a,b = j*n+i,j*n+(i+1)%n
                    faces.write(struct.pack("<6I",a,b,b+n,a,b+n,a+n))
    cloth = []
    for j in range(21):
        y = (.008 if raised else -.088)+.004*j
        fold = .0022*(1-math.cos(math.pi*max(0,j-4)/2))
        cloth.append((y,radius(y)+.00149+fold))
    rings("body0",[(j*.008,radius(j*.008)) for j in range(-24,16)])
    rings("cloth",cloth)
    rings("reference",[(y,r*(1-shrink*max(0,1-i/6))) for i,(y,r) in enumerate(cloth)])


def tilted(root, slope=0., gap=.00149):
    root.mkdir()
    def panel(i,j):
        x = .005*(i-3)
        return x,slope*x,.005*(j-3)
    grid(root, "body0", 7, 7, panel)
    grid(root, "cloth", 5, 5,
         lambda i,j: tuple(a+b for a,b in zip(panel(i+1,j+1),(0,gap,0))))


def probe(exe, sdk, root, name, source, mode="balanced", steps=120, substeps=8, mu=.35, expect=None):
    env = os.environ.copy()
    paths = [str(sdk/"Release/bin"), str(sdk/"vcpkg_installed/x64-windows/bin")]
    env["PATH"] = os.pathsep.join(paths+[env["PATH"]])
    dest = root/name
    command = [exe,paths[0],dest,root/source,mode,steps,substeps,mu]
    with (root/(name+".log")).open("xb") as log:
        result = subprocess.run(list(map(str,command)), env=env, stdout=log, stderr=subprocess.STDOUT)
    log = (root/(name+".log")).read_bytes().decode("utf-8","replace")
    print(name, log.splitlines()[-1:] or ["no output"], flush=True)
    if expect:
        assert result.returncode and expect in log, name
        return []
    if result.returncode:
        raise RuntimeError(name+" failed\n"+log[-1600:])
    if mode not in ("ordinary","reference"):
        data = json.loads((dest/"sag-free.json").read_text())
        assert data["factorization"] == "multifrontal-llt"
        assert 0 <= data["factor_s"] <= data["solve_s"] <= data["fit_s"]
        assert data["rms_residual_m_s2"] < 1e-3
        assert (dest/"sag-free.bin").stat().st_size == data["edges"]*32
    if (dest/"steps.csv").exists():
        with (dest/"steps.csv").open(newline="") as source_file:
            rows = [{k:float(v) for k,v in row.items()} for row in csv.DictReader(source_file)]
        assert len(rows) == steps and all(math.isfinite(v) for row in rows for v in row.values())
        with (dest/"startup.csv").open(newline="") as stream:
            early = list(csv.DictReader(stream))
        assert len(early) == substeps and all(float(r["kinetic_J"]) >= 0 for r in early)
        print(rows[-1], flush=True)
        return rows
    return []


def centers(source, output):
    points = list(struct.iter_unpack("<3f",(source/"cloth.xyz").read_bytes()))
    mass = [0.0]*len(points)
    for ids in struct.iter_unpack("<3I",(source/"cloth.tri").read_bytes()):
        a,b,c = [points[i] for i in ids]
        u,v = [[p[i]-a[i] for i in range(3)] for p in (b,c)]
        area2 = math.sqrt(sum((u[i-1]*v[i]-v[i-1]*u[i])**2 for i in range(3)))
        for i in ids:
            mass[i] += area2
    with (output/"frames.bin").open("rb") as stream:
        while True:
            data = stream.read(12*len(points))
            if not data:
                break
            assert len(data) == 12*len(points)
            yield sum(m*p[1] for m,p in zip(mass,struct.iter_unpack("<3f",data)))/sum(mass)


def run(exe, sdk, root):
    strip(root/"strip")
    strip(root/"fold", True)
    shoulder(root/"arch")
    shoulder(root/"air", .005)
    shoulder(root/"overlap", .0009)
    tilted(root/"ramp", .15)
    tilted(root/"pierced", gap=0.)
    tilted(root/"boundary", gap=.001)
    layers(root/"pair")
    layers(root/"loose", supported=False)
    sleeve(root/"lower")
    sleeve(root/"muscle",raised=True)
    sleeve(root/"tight",shrink=.035)
    def case(*args,**kwargs):
        return probe(exe,sdk,root,*args,**kwargs)
    for name,angle in (("tip",0),("hinge",.46)):
        analytic(root/name,angle)
        for suffix,mode in (("C","reference"),("A","ordinary"),("B","balanced")):
            rows = case(name+suffix,name,mode,steps=80)
            deviation = max(r["max_m"] for r in rows)
            assert deviation>1e-6 if suffix=="A" else deviation<1e-6, (name,suffix,deviation)
    case("gradient","fold","check")
    case("unsupported","air","fit",expect="insufficient support")
    case("invalid","overlap","fit",expect="Initial gap violation")
    case("crossing","pierced","fit",expect="Initial gap violation")
    case("equal","boundary","equal",expect="Initial gap violation")
    case("island","loose","fit",expect="insufficient support")
    double = case("parallel","pair",steps=64)
    assert max(row["max_m"] for row in double)<.0005
    fit = json.loads((root/"parallel/sag-free.json").read_bytes())
    assert fit["components"]==2 and fit["support_normals"]==0
    case("incline","ramp","fit",expect="insufficient support")
    case("taper","lower","fit",expect="insufficient support")
    case("tipGradient","tip","check")
    case("hingeGradient","hinge","check")
    assert case("falls","air","ordinary",steps=8)[0]["mean_y_m"]<-.0001
    for name,mu in (("friction",.35),("smoothCuff",0.)):
        held = case(name,"muscle",steps=240,mu=mu)
        assert max(row["max_m"] for row in held) < .0001
    # A 3.5% reduction in natural circumference can delay the fall on a
    # downward taper. It cannot be counted as a normal-force support.
    short = case("tighter","tight","reference",steps=48)
    sliding = case("sliding","tight","reference",steps=48,mu=0)
    assert -.005 < short[-1]["mean_y_m"] < -.0005
    assert sliding[-1]["mean_y_m"] < -.03
    ordinary = case("normal","strip","ordinary")
    loaded = case("loaded","strip")
    assert ordinary[-1]["p95_m"] > .0002
    assert max(r["max_m"] for r in loaded) < 1e-6
    assert max(r["max_m"] for r in case("folded","fold")) < 1e-6
    baseline = case("drape","arch","ordinary")
    assert max(r["p95_m"] for r in baseline) > .002
    for rows in (case("contact","arch"),case("smooth","arch",mu=0),case("moving","arch","moving")):
        assert max(r["max_m"] for r in rows) < .0005
        assert max(r["tracking_m"] for r in rows) < .0005
    case("release","arch","release",steps=44)
    heights = list(centers(root/"arch",root/"release"))
    acceleration = [(a-2*b+c)*900 for a,b,c in zip(heights,heights[1:],heights[2:])]
    assert len(heights)==5 and max(abs(a+9.81) for a in acceleration[-2:]) < .01, acceleration
    pull = case("pull","strip","pull")
    assert pull[39]["max_m"] > .02 and pull[-1]["max_m"] < .018
    # Check the actual CUDA step at finite rotation. Both runs must use
    # the same coefficients. A lagged tensile force leaves a non-radial
    # residual even with no contacting surface or cloth bending.
    for name, mode in (("swing", "pull"), ("legacy", "lagged-pull")):
        swing = case(name, "tip", mode, steps=48, substeps=1)
        assert swing[39]["max_m"] > .02 and .01 < swing[40]["max_m"] < .02
    assert (root/"swing/sag-free.bin").read_bytes() == (root/"legacy/sag-free.bin").read_bytes()
    implicit = release_error(root/"swing")
    lagged = release_error(root/"legacy")
    assert implicit < .2 and lagged > 1., (implicit, lagged)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe",type=Path)
    parser.add_argument("sdk",type=Path)
    parser.add_argument("test_project",nargs="?")
    options = parser.parse_args()
    base = Path(options.test_project)/"data" if options.test_project else None
    if base:
        base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base, prefix="sag-free-") as folder:
        run(options.exe, options.sdk, Path(folder))
