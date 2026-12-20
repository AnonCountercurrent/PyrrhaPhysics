"""Motion output with a real UV split on a two-triangle synthetic panel."""
import json
import struct
from uuid import uuid4

from bake_contract import call, digest
from bake_worker import invoke
from clip_receiver import prepare


def split(folder, doc):
    # Transfer the same two triangles with separate corners on the common edge.
    path=folder/"layout.bin"
    raw=path.read_bytes()
    assert len(raw)==200 and struct.unpack_from("<6I",raw,120)==(0,1,2,2,1,3)
    uv=(.13,.86, .08,.23, .41,.23, .91,.21, .59,.25, .87,.80)
    updated=raw[:144]+struct.pack("<6I12f",*range(6),*uv)
    path.write_bytes(updated)
    doc.update(layoutBytes=len(updated),layoutSha256=digest(updated))
    doc["receiver"]["uvCount"]=6
    # The source normals vary across each face so zero padding work cannot
    # accidentally produce the same image.
    path=folder/"poses.bin"
    data=bytearray(path.read_bytes())
    for i, row in enumerate(doc["samples"]):
        start=i*484
        assert row["frame"]==i-1 and struct.unpack_from("<i",data,start)[0]==i-1
        for corner in (0,5):
            struct.pack_into("<3f",data,start+100+12*corner,.15,.4+.2*i,1.)
        row["sha256"]=digest(data[start:start+484])
    path.write_bytes(data)


def check(baker,worker,producer,probe,project):
    base=project/"data"/"pyrrha"
    maps=base/"clipMaps"
    switch=["--seam-padding"]

    def setup(padding=3,cut=True,bits=16):
        tex=dict(width=64,height=32,padding=padding,bits=bits,invertGreen=(bits==8))
        _,clip,sha=prepare(worker,producer,project,texture=tex,fixture=split if cut else None)
        key=uuid4().hex
        stamp=call(probe,"create",project,key,clip,sha)
        return ["--project",str(project),"--receiver",key,"--expect",stamp]

    for args, why in ((setup(cut=False),"No UV cuts"),(setup(padding=0),"nonzero"),
                      (setup(padding=64),"No eligible")):
        error=invoke([baker,"inspect-motion",*args,*switch],1)[0]
        assert why in error["message"],error

    for bits in (8,16):
        args=setup(bits=bits)
        inspect=[baker,"inspect-motion",*args]
        for extra in (["--bad-padding"],switch*2,["--seam-padding","1"]):
            invoke(inspect+extra,1)
        ordinary=invoke(inspect)[0]
        review=invoke(inspect+switch+["--request",uuid4().hex])[0]
        a,b=ordinary["report"],review["report"]
        assert "seamPadding" not in a and a["samplesSha256"]!=b["samplesSha256"]
        assert {k:v for k,v in a.items() if k!="samplesSha256"}=={
            k:v for k,v in b.items() if k not in ("samplesSha256","seamPadding")}
        seam=b["seamPadding"]
        assert seam["algorithm"]=="cutLinear" and seam["version"]==1
        assert 0<seam["pixels"]<=b["mapping"]["padded"] and b["mapping"]["seams"]==1
        assert review["reviewSha256"]!=ordinary["reviewSha256"]
        key=uuid4().hex
        target=maps/key
        render=[baker,"render-motion",*args,"--id",key,"--review"]
        normal=render+[ordinary["reviewSha256"]]
        enhanced=render+[review["reviewSha256"]]
        for cmd in (normal+switch,enhanced):
            failure=invoke(cmd,1)[0]
            assert "review changed" in failure["message"] and not target.exists()
            assert not any(f.name.startswith(".") and key in f.name for f in maps.iterdir())
        nonce=uuid4().hex
        marker=base/"clipReceivers"/args[3]/("cancel-"+nonce+".request")
        marker.touch()
        invoke(enhanced+switch+["--request",nonce],2)
        assert not target.exists()
        marker.unlink()
        done=invoke(enhanced+switch)[0]
        assert done["report"]==b
        verify=[baker,"verify-motion",*args,"--id",key,"--batch",done["batchSha256"]]
        assert invoke(verify)[0]==dict(done,verified=True)
        invoke(verify+switch,1)
        index=[baker,"inspect-motion-index",*args[:2],"--id",key,"--batch",done["batchSha256"]]
        assert json.loads(call(*index))["report"]==b
        invoke(index+switch,1)
        path=target/"motion.json"
        stamp=target/"motion.sha256"
        raw=path.read_bytes()
        original=raw.split(b'"review":',1)[1].split(b',"reviewSha256":',1)[0]
        assert digest(original)==review["reviewSha256"]
        tag=json.dumps(seam,sort_keys=True,separators=(",",":")).encode()
        assert tag in original
        for forged, trusted_header in ((dict(seam,pixels=0),False),(dict(seam,algorithm="unknown"),False),
                                       (dict(seam,version=2),False),(dict(seam,pixels=True),False),
                                       (dict(seam,extra=1),False),({},False),
                                       (dict(seam,pixels=seam["pixels"]-1),True)):
            new=original.replace(tag,json.dumps(forged,sort_keys=True,separators=(",",":")).encode())
            altered=raw.replace(original,new).replace(digest(original).encode(),digest(new).encode())
            path.write_bytes(altered)
            stamp.write_bytes((digest(altered)+"\n").encode())
            if not trusted_header:
                invoke(index[:-1]+[digest(altered)],1)
            invoke(verify[:-1]+[digest(altered)],1)
        path.write_bytes(raw)
        stamp.write_bytes((digest(raw)+"\n").encode())
        assert invoke(verify)[0]==dict(done,verified=True)
