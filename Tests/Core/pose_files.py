"""Read exact PNG samples and compare with independent integer references."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib


def paeth(a,b,c):
    p=a+b-c
    x,y,z=abs(p-a),abs(p-b),abs(p-c)
    return a if x<=y and x<=z else (b if y<=z else c)


def decode(body,width,height,depth):
    assert body[:8]==b"\x89PNG\r\n\x1a\n"
    cursor=8
    compressed=bytearray()
    chunks=[]
    while cursor<len(body):
        count,name=struct.unpack_from(">I4s",body,cursor)
        payload=body[cursor+8:cursor+8+count]
        crc=struct.unpack_from(">I",body,cursor+8+count)[0]
        assert crc==zlib.crc32(name+payload)
        cursor+=count+12
        chunks.append(name)
        if name==b"IHDR":
            assert struct.unpack(">IIBBBBB",payload)==(width,height,depth,2,0,0,0)
        elif name==b"IDAT":
            compressed.extend(payload)
        else:
            assert name in (b"pHYs",b"IEND",b"tEXt",b"tIME"),name
    assert chunks[0]==b"IHDR" and chunks[-1]==b"IEND" and chunks.count(b"IHDR")==1
    stride=width*3*depth//8
    bpp=3*depth//8
    raw=zlib.decompress(compressed)
    assert len(raw)==height*(stride+1)
    previous=bytearray(stride)
    output=bytearray()
    for y in range(height):
        i=y*(stride+1)
        mode=raw[i]
        assert mode in range(5)
        line=bytearray(raw[i+1:i+stride+1])
        if mode:
            for k in range(stride):
                a=line[k-bpp] if k>=bpp else 0
                b=previous[k]
                if mode==1:
                    bias=a
                elif mode==2:
                    bias=b
                elif mode==3:
                    bias=(a+b)//2
                else:
                    bias=paeth(a,b,previous[k-bpp] if k>=bpp else 0)
                line[k]=(line[k]+bias)&255
        output.extend(line)
        previous=line
    if depth==16:
        output[::2],output[1::2]=output[1::2],output[::2]
    return output


def read_pose(folder):
    content=(folder/"pose.json").read_bytes()
    assert sha256(content).hexdigest()==(folder/"pose.sha256").read_text().strip()
    meta=json.loads(content)
    assert meta["format"]=="pyrrha.pose" and meta["version"]==1
    assert (meta["colorSpace"],meta["origin"],meta["byteOrder"])==("linear","upperLeft","little")
    data={}
    for key,expected in [("normal","normal.png"),("risk","risk.png"),("deviation","deviation.f32")]:
        item=meta[key]
        assert item["path"]==expected
        body=(folder/expected).read_bytes()
        assert len(body)==item["bytes"] and sha256(body).hexdigest()==item["sha256"]
        if key!="deviation":
            body=decode(body,meta["width"],meta["height"],item["bitsPerChannel"])
            assert sha256(body).hexdigest()==item["decodedSha256"]
        data[key]=body
    return meta,data


def test(exe,folder):
    def trial(path,depth,mode,valid):
        step=subprocess.run([str(exe),str(path),str(depth),mode],capture_output=True,timeout=15)
        assert step.returncode==(0 if valid else 1),(mode,step.stderr)
        assert not Path(str(path)+".partial").exists(),mode
        if mode=="cancel":
            assert b"cancel" in step.stderr
    for bits in (8,16):
        dest=folder/("姿势 {} 位".format(bits))
        trial(dest,bits,"ok",True)
        before=(dest/"pose.json").read_bytes()
        trial(dest,bits,"ok",False)
        assert (dest/"pose.json").read_bytes()==before
        spec,data=read_pose(dest)
        assert spec["width"]==7 and spec["height"]==3 and spec["frame"]==-9
        assert spec["normal"]["bitsPerChannel"]==bits and spec["risk"]["bitsPerChannel"]==8
        for r in range(3):
            for c in range(7):
                i=7*r+c
                d=[0,0,1] if c==6 else [0,0,0]
                if c!=6:
                    d[(c+r)%3]=1 if c<3 else -1
                rgb=struct.unpack_from("<3B" if bits==8 else "<3H",data["normal"],i*(3*bits//8))
                assert rgb==tuple({0:1<<(bits-1),1:(1<<bits)-1,-1:0}[v] for v in d)
                risk=struct.unpack_from("3B",data["risk"],3*i)
                assert risk==(255*(c<6),255*(c<6 and d[2]<=0),255*(c<6 and i>5))
                assert struct.unpack_from("<f",data["deviation"],4*i)[0]==(0 if c==6 else i)
    for mode in ("bad","empty","depth","short","order","cancel"):
        path=folder/mode
        trial(path,16,mode,False)
        assert not path.exists()
    hold=folder/"existing.partial"
    hold.mkdir()
    (hold/"normal.png").write_bytes(b"unchanged")
    assert subprocess.call([str(exe),str(folder/"existing"),"8","ok"])==1
    assert (hold/"normal.png").read_bytes()==b"unchanged"
    print("Verified linear RGB8/16, masks, distances, checksums, cancellation and existing paths")


if __name__=="__main__":
    base=Path(sys.argv[2])/"data" if len(sys.argv)>2 and sys.argv[2] else None
    with tempfile.TemporaryDirectory(prefix="Pyrrha pose ",dir=base) as temp:
        test(Path(sys.argv[1]),Path(temp))
