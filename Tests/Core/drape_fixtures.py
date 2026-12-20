"""Exercise nearest points, disjoint self contact, and independent frame reads."""
from array import array
import csv
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def test(exe,root):
    source = root/"pair.bin"
    report = root/"pairs.csv"
    distances = root/"band.f32"
    triangle = [0,0,0, 1,0,0, 0,1,0]
    sheet = [0,0,.25, 1,0,.25, 0,1,.25]
    wall = [.25,.25,-.125,.25,.25,.125,.5,.125,.125]
    def translated(d):
        return [v+(d if i%3==2 else 0.) for i,v in enumerate(triangle)]
    with source.open("xb") as f:
        f.write(struct.pack("<II",1,3))
        for _ in range(2):
            f.write(struct.pack("<II",6,2))
            array("I",range(6)).tofile(f)
        for mesh in (sheet,wall,sheet):
            array("f",triangle+mesh+translated(.375)+translated(1.)).tofile(f)
    cmd = [str(exe),str(source),str(report),str(distances)]
    subprocess.run(cmd,check=True)
    with report.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows)==3
    assert [float(r["garment_mm"]) for r in rows] == [250.,0.,250.]
    assert [float(r["body_mm"]) for r in rows] == [625.]*3
    assert [float(r["gap_mm"]) for r in rows] == [125.,250.,125.]
    values = struct.unpack("<18f",distances.read_bytes())
    assert values[:6]==values[-6:]==(.375,)*3+(.125,)*3
    assert values[6:12]==(.375,)*3+(.5,.25,.25)
    previous = report.read_bytes(),distances.read_bytes()
    assert subprocess.run(cmd,capture_output=True).returncode
    assert previous==(report.read_bytes(),distances.read_bytes())
    for n in (1,2,8):
        path = root/("threads-{}".format(n))
        path.mkdir()
        out = path/"out.csv"
        points = path/"points.f32"
        subprocess.run([str(exe),str(source),str(out),str(points),str(n)],check=True)
        assert previous==(out.read_bytes(),points.read_bytes())
    raw = source.read_bytes()
    for i,malformed in enumerate((raw[:-1],raw+b"!",raw[:4]+bytes(4)+raw[8:],
                                  raw[:4]+struct.pack("<I",0xffffffff)+raw[8:])):
        bad = root/("malformed-{}".format(i))
        bad.write_bytes(malformed)
        out = root/("bad-{}.csv".format(i))
        assert subprocess.run([str(exe),str(bad),str(out)],capture_output=True).returncode
        assert not out.exists()
    for pick in ("0","9","-1","8junk",""):
        out,points = root/"bad.csv",root/"bad.f32"
        invalid = [str(exe),str(source),str(out),str(points),pick]
        assert subprocess.run(invalid,capture_output=True).returncode
        assert not out.exists() and not points.exists()
    path = root/"old"
    path.write_bytes(b"protected")
    assert subprocess.run([str(exe),str(source),str(root/"fresh"),str(path),"4"],
                          capture_output=True).returncode
    assert path.read_bytes()==b"protected" and not (root/"fresh").exists()
    corrupted = root/"broken-face.bin"
    data = bytearray(raw)
    struct.pack_into("<I",data,16,0xffffffff)
    corrupted.write_bytes(data)
    assert subprocess.run([str(exe),str(corrupted),str(root/"partial"),str(root/"block"),"3"],
                          capture_output=True).returncode
    assert not (root/"partial").read_bytes()


if __name__=="__main__":
    directory = Path(sys.argv[2])/"data" if len(sys.argv)>2 and sys.argv[2] else None
    if directory:
        directory.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix="Drape-",dir=directory) as tmp:
        test(sys.argv[1],Path(tmp))
    print("Distance probe checked with an intermittent self crossing.")
