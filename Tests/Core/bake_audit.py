"""Independent, offline audit of uniform cloth subdivisions and pose transfer."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"Source/Python"))
from pyrrha_sequence import Sequence


def need(ok,message):
    if not ok:
        raise ValueError(message)


def length(x):
    return np.linalg.norm(x,axis=-1)


def unit(x):
    mag = length(x)
    need(np.all(np.isfinite(mag)) and mag.min()>1e-12,"Invalid normal or collapsed face")
    return x/mag[...,None]


def dot(a,b):
    return np.einsum("...i,...i->...",a,b)


def stats(x):
    return dict(zip(("min","median","p95","p99","max"),map(float,np.percentile(x,[0,50,95,99,100]))))


def degrees(a,b):
    return np.degrees(np.arccos(np.clip(dot(unit(a),unit(b)),-1,1)))


def area_normal(p):
    return np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0])


def signed_area(uv):
    u,v = uv[:,1]-uv[:,0],uv[:,2]-uv[:,0]
    return (u[:,0]*v[:,1]-u[:,1]*v[:,0])/2


def overlap(uv):
    # Separating-axis test. Shared edges and vertices do not count as overlap.
    center = uv.mean(axis=1)
    pairs = cKDTree(center).query_pairs(2*length(uv-center[:,None]).max(),output_type="ndarray")
    if not len(pairs):
        return pairs
    one,two = uv[pairs[:,0]],uv[pairs[:,1]]
    good = np.all(np.minimum(one.max(1),two.max(1))-np.maximum(one.min(1),two.min(1))>1e-12,axis=1)
    a,b = one[good],two[good]
    if not len(a):
        return pairs[good]
    edges = np.concatenate((np.roll(a,-1,axis=1)-a,np.roll(b,-1,axis=1)-b),axis=1)
    axes = unit(edges)[:,:,[1,0]]
    axes[:,:,1] *= -1
    x,y = [np.einsum("nki,nji->nkj",axes,t) for t in (a,b)]
    interior = np.minimum(x.max(2),y.max(2))-np.maximum(x.min(2),y.min(2))
    return pairs[good][np.all(interior>1e-12,axis=1)]


def uv_audit(faces,ids,table):
    need(ids.shape==faces.shape and ids.min()>=0 and ids.max()<len(table),"Unmapped UV")
    uv = table[ids]
    need(np.isfinite(uv).all(),"Invalid UV position")
    area = signed_area(uv)
    need(np.all(np.abs(area)>1e-12),"Collapsed UV triangle")
    pairs = overlap(uv)
    seams = border = 0
    graph = [set() for _ in faces]
    edges = {}
    for index,(f,v) in enumerate(zip(faces,ids)):
        for a,b in ((0,1),(1,2),(2,0)):
            key = tuple(sorted((f[a],f[b])))
            edges.setdefault(key,[]).append((index,v[a],v[b]) if f[a]<f[b] else (index,v[b],v[a]))
    for values in edges.values():
        need(len(values)<=2,"Nonmanifold edge")
        if len(values)==1:
            border += 1
        elif values[0][1:]!=values[1][1:]:
            seams += 1
        else:
            i,j = [v[0] for v in values]
            graph[i].add(j)
            graph[j].add(i)
    charts = 0
    remaining = set(range(len(faces)))
    while remaining:
        charts += 1
        stack = [remaining.pop()]
        while stack:
            for other in graph[stack.pop()]:
                if other in remaining:
                    remaining.remove(other)
                    stack.append(other)
    return dict(seams=seams,boundary=border,charts=charts,negative=int((area<0).sum()),
                area=float(np.abs(area).sum()),min=uv.min(axis=(0,1)).tolist(),
                max=uv.max(axis=(0,1)).tolist(),overlapPairs=len(pairs),
                firstPair=pairs[0].tolist() if len(pairs) else None)


def grid(n):
    # Enumerate each triangle by integer coordinates in the parent, without
    # consulting either mesh's vertex IDs, face IDs or UVs.
    corners = []
    for i in range(n):
        for j in range(n-i):
            a,b,c = (i,j),(i+1,j),(i,j+1)
            corners.append((a,b,c))
            if i+j<n-1:
                corners.append(((i+1,j+1),c,b))
    xy = np.asarray(corners,dtype=np.int32)
    return np.concatenate((n-xy.sum(2,keepdims=True),xy),axis=2)


def cells(low,lf,high,hf,n,tolerance=5e-7):
    need(type(n) is int and 1<=n<=64 and len(hf)==len(lf)*n*n,"Wrong cell count")
    need(np.all(np.isfinite(high)) and np.all(np.isfinite(low)),"Invalid coordinates")
    for p,f in ((low,lf),(high,hf)):
        need(f.shape[1]==3 and f.min()>=0 and f.max()<len(p),"Invalid face")
        need(len(np.unique(f))==len(p),"Missing vertices")
        need(len(np.unique(np.sort(f,axis=1),axis=0))==len(f),"Duplicate faces")
        unit(area_normal(p[f]))
    lattice = grid(n)
    expected = np.einsum("jkl,ilm->ijkm",lattice/n,low[lf])
    dist,ids = cKDTree(high).query(expected,k=2)
    need(dist[...,0].max()<=tolerance,"Reference points differ")
    need(dist[...,1].min()>tolerance,"Ambiguous reference points")
    match = ids[...,0].reshape(-1,3)
    need(len(np.unique(match))==len(high),"Unmatched source vertex")
    lookup = {tuple(sorted(f)):i for i,f in enumerate(hf)}
    b = lattice.reshape(-1,3,3)
    parent = np.full(len(hf),-1,dtype=np.int32)
    bary = np.empty((len(hf),3,3),dtype=np.int32)
    for k,tri in enumerate(match):
        face = lookup.get(tuple(sorted(tri)))
        need(face is not None and parent[face]==-1,"Missing or repeated subtriangle")
        offset = list(tri).index(hf[face,0])
        need(tri[(offset+1)%3]==hf[face,1],"Reversed cell")
        parent[face] = k//(n*n)
        bary[face] = b[k%(n*n),[(offset+c)%3 for c in range(3)]]
    need(parent.min()>=0 and np.all(bary.sum(axis=2)==n),"Incomplete or invalid cell mapping")
    corner = np.argmax(lattice.reshape(-1,3),axis=0)
    anchors = ids[...,0].reshape(len(lf),-1)[:,corner]
    low_to_high = np.full(len(low),-1,dtype=np.int32)
    low_to_high[lf] = anchors
    need(np.all(low_to_high[lf]==anchors) and len(np.unique(anchors))==len(low),"Broken shared edge")
    return dict(parent=parent,bary=bary,anchors=low_to_high,segments=np.array(n)),dict(
        peakMm=float(dist[...,0].max()*1000),nearestOtherMm=float(dist[...,1].min()*1000),
        toleranceMm=tolerance*1000)


def recipe(mapping,hf,high,lf,transfer):
    # Independently recover the original generation order from its per-face
    # block format. Compare every recorded vertex with the inferred lattice.
    n = mapping["segments"]
    rows = np.array(mapping["parent"])
    need(rows.shape==(len(high),4) and rows.dtype.kind in "iu","Invalid recipe")
    group = hf.reshape(-1,n*n,3)
    original = group[:,[0,-1,2*(n-1)],[0,1,2]]
    source = transfer["anchors"][lf]
    need(np.array_equal(source,original),"Unexpected original face order")
    need(np.array_equal(transfer["parent"],np.repeat(np.arange(len(lf)),n*n)),"Different parent cells")
    f,w = rows[:,0],rows[:,1:]
    need(f.min()>=0 and f.max()<len(lf) and w.min()>=0 and np.all(w.sum(1)==n),"Invalid recipe weights")
    expected = np.einsum("ni,nij->nj",w/n,high[original[f]])
    need(length(expected-high).max()<5e-7,"Invalid recipe reference position")
    # An edge vertex can be named by either adjacent face. Compare sparse
    # support on original vertex IDs so the shared sample stays unambiguous.
    def key(v,weights):
        return tuple(sorted((a,b) for a,b in zip(v,weights) if b))
    keys = [key(v,s) for v,s in zip(original[f],w)]
    for tri,parent,local in zip(hf,transfer["parent"],transfer["bary"]):
        for i,weights in zip(tri,local):
            need(keys[i]==key(source[parent],weights),"Inconsistent parent support")
    return float(length(expected-high).max()*1000)


def fuzz(lp,lf,hp,hf,transfer):
    def reject(fn):
        try:
            fn()
        except ValueError:
            return
        raise AssertionError("Expected rejection")
    n = int(transfer["segments"])
    # Permute both vertex arrays, triangle order and cyclic start corners.
    rng = np.random.default_rng(45)
    a,b = rng.permutation(len(lp)),rng.permutation(len(hp))
    c,d = rng.permutation(len(lf)),rng.permutation(len(hf))
    changed_l = np.roll(np.argsort(a)[lf[c]],1,axis=1)
    changed_h = np.roll(np.argsort(b)[hf[d]],-1,axis=1)
    other,_ = cells(lp[a],changed_l,hp[b],changed_h,n)
    assert np.array_equal(c[other["parent"]],transfer["parent"][d])
    assert np.array_equal(b[other["anchors"]],transfer["anchors"][a])
    assert np.array_equal(other["bary"],np.roll(transfer["bary"][d],(-1,1),axis=(1,2)))

    reject(lambda:cells(lp,lf,hp,hf[1:],n))
    repeat = hf.copy()
    repeat[-1] = repeat[0]
    reject(lambda:cells(lp,lf,hp,repeat,n))
    flip = hf.copy()
    flip[0] = flip[0,::-1]
    reject(lambda:cells(lp,lf,hp,flip,n))
    collapsed = lp.copy()
    collapsed[lf[0,0]] = lp[lf[0,1]]
    reject(lambda:cells(collapsed,lf,hp,hf,n))
    other = hp.copy()
    other[12,0] += 0.0002
    reject(lambda:cells(lp,lf,other,hf,n))

    uv = np.asarray([[0,0],[1,0],[1,1],[0,1],[0,0],[1,1],[0,1]],dtype=float)
    f = np.asarray([[0,1,2],[0,2,3]])
    assert not uv_audit(f,f,uv)["overlapPairs"]
    ids = np.array([[0,1,2],[4,6,5]])
    cut = uv_audit(f,ids,uv)
    assert cut["negative"]==1 and cut["seams"]==1 and cut["charts"]==2 and not cut["overlapPairs"]
    uv[-1] = (1,0)
    assert uv_audit(f,ids,uv)["overlapPairs"]==1
    uv[-1] = (0.3,0.1)
    assert uv_audit(f,ids,uv)["overlapPairs"]==1
    uv[-1] = (0.2,0.2)
    reject(lambda:uv_audit(f,ids,uv))
    ids[0,2] = -1
    reject(lambda:uv_audit(f,ids,uv))


def flatten_uv(seq):
    return (np.asarray(seq.mesh.uv_ids).reshape(-1,3).astype(int),
            np.asarray(seq.mesh.uv).reshape(-1,2).astype(float))


def reference_xyz(seq):
    return np.asarray(seq.bind_pose().world()).reshape(-1,3)


def read(folder,t,key,attr,report):
    path = folder/str(t)/(key+"-"+attr+".bin")
    data = path.read_bytes()
    need(sha256(data).hexdigest()==report["files"][str(t)][key][attr],"Wrong Maya reference hash")
    positions = attr=="pointsCm"
    raw = np.frombuffer(data,dtype="<f8" if positions else "<f4").reshape(-1,3).astype(float)
    return raw*0.01 if positions else raw


def audit_frame(folder,report,t,hf,lf,transfer):
    def get(key,attr):
        return read(folder,t,key,attr,report)
    p,b = transfer["parent"],transfer["bary"]/int(transfer["segments"])
    # A sample at every high-resolution triangle centroid. Report equally
    # weighted triangle statistics, not screen or final texture coverage.
    center = b.mean(axis=1)
    hp = get("high","pointsCm")
    high = hp[hf]
    high_center = high.mean(axis=1)
    high_flat = unit(area_normal(high))
    high_normal = unit(get("high","normals").reshape(-1,3,3).mean(axis=1))
    data = {"frame":t}
    for key in ("low","skin"):
        lp = get(key,"pointsCm")
        low = lp[lf]
        geom = unit(area_normal(low))[p]
        flat = degrees(geom,high_flat)
        offset = high_center-np.einsum("ni,nij->nj",center,low[p])
        normal = get(key,"normals").reshape(-1,3,3)
        sampled = unit(np.einsum("ni,nij->nj",center,normal[p]))
        smooth = degrees(sampled,high_normal)
        corners = unit(normal.reshape(-1,3))
        tangent = unit(get(key,"tangent"))
        across = unit(get(key,"across"))
        basis = np.stack([tangent,across,corners],axis=1)
        interp = np.einsum("ni,nijk->njk",center,basis.reshape(-1,3,3,3)[p])
        det = np.linalg.det(interp)
        need(np.min(abs(det))>1e-9,"Collapsed interpolated tangent basis")
        # Solve the full frame, then compare with using a projection onto
        # its three un-normalized interpolated axes.
        exact = np.linalg.solve(interp.transpose(0,2,1),high_normal[:,:,None])[:,:,0]
        back = unit(np.einsum("ni,nij->nj",unit(exact),interp))
        cheap = np.einsum("ni,nji->nj",high_normal,interp)
        wrong = unit(np.einsum("ni,nij->nj",unit(cheap),interp))
        data[key] = dict(centerMm=stats(length(offset)*1000),
                         normalOffsetMm=stats(abs(dot(offset,sampled))*1000),
                         anchorsMm=stats(length(lp-hp[transfer["anchors"]])*1000),
                         flatDegrees=stats(flat),smoothDegrees=stats(smooth),
                         nonPositiveZ=int(np.sum(exact[:,2]<=0)),
                         oppositeNormal=int(np.sum(smooth>=90)),flippedFlat=int((flat>=90).sum()),
                         beyond30=int((smooth>30).sum()),
                         negativeHandedness=int((det<0).sum()),minAbsDet=float(abs(det).min()),
                         cornerOrthogonalError=float(abs(basis@basis.transpose(0,2,1)-np.eye(3)).max()),
                         recoveredDegrees=stats(degrees(high_normal,back)),
                         transposeDegrees=stats(degrees(high_normal,wrong)))
    return data


def run(folder,recipe_path):
    meta = json.loads((folder/"reference.json").read_bytes())
    root = folder.parent/"pyrrha"/"sequences"
    h,l = [Sequence(root/meta[key],verify=False) for key in ("high","low")]
    need(h.info["source"]==l.info["source"] and h.info["source"]["jobId"]==meta["job"],"Wrong source")
    need(h.frames==l.frames and h.info["bindFrame"]==l.info["bindFrame"]==meta["bind"],"Mismatched time")
    need(h.info["target"]["kind"]=="simulation" and l.info["target"]["kind"]=="wrap","Wrong targets")
    need(h.info["source"]["backend"]=="uipc.cuda","Use a physical take")
    for sequence in (h,l):
        need(sequence.info["includeBindPose"] and max(sequence.mesh.counts)==3,"Expected bound triangles")
        order = sequence.bind_pose().triangles
        need(np.array_equal(order,np.arange(len(order))),"Non-canonical corner order")
        for t in sequence.frames:
            need(sequence.frame(t).triangles==order,"Triangulation changed")
    mapping = json.loads(recipe_path.read_bytes())
    hf,lf = [np.asarray(s.mesh.corners,dtype=np.int32).reshape(-1,3) for s in (h,l)]
    hp,lp = [reference_xyz(s) for s in (h,l)]
    transfer,quality = cells(lp,lf,hp,hf,mapping["segments"])
    quality["recipeMm"] = recipe(mapping,hf,hp,lf,transfer)
    fuzz(lp,lf,hp,hf,transfer)
    hu,hv = flatten_uv(h)
    lu,lv = flatten_uv(l)
    atlas = uv_audit(lf,lu,lv)
    need(not atlas["overlapPairs"],"Receiver needs a unique UV atlas")
    expected = np.einsum("nij,njk->nik",transfer["bary"]/mapping["segments"],
                         lv[lu[transfer["parent"]]])
    quality["uvDifference"] = float(length(hv[hu]-expected).max())
    # No comparison uses nearest points in a posed frame or a shared UV ID.
    quality["pointsOutOfOrder"] = int(np.sum(transfer["anchors"]!=np.arange(len(lp))))
    frames = [audit_frame(folder,meta,t,hf,lf,transfer) for t in meta["frames"]]
    report = dict(coverage=atlas,quality=quality,segments=mapping["segments"],
                  frames=frames,vertices=len(hp),cells=len(hf),parents=len(lf),
                  high=h.info["mesh"]["sha256"],low=l.info["mesh"]["sha256"],
                  recipe=sha256(recipe_path.read_bytes()).hexdigest())
    np.savez_compressed(folder/"transfer.npz",**transfer)
    report["transfer"] = sha256((folder/"transfer.npz").read_bytes()).hexdigest()
    (folder/"audit.json").write_text(json.dumps(report,allow_nan=False,indent=2),encoding="utf8")
    print("Atlas",atlas)
    print("Mapping",quality)
    for r in frames:
        print(r["frame"]," ".join("{} mm p95/max {:.4f}/{:.4f} deg p95/max {:.2f}/{:.2f} Z- {}".format(
            name,k["centerMm"]["p95"],k["centerMm"]["max"],k["smoothDegrees"]["p95"],
            k["smoothDegrees"]["max"],k["nonPositiveZ"]) for name,k in (("skin",r["skin"]),("low",r["low"]))))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("recipe",type=Path)
    args = parser.parse_args()
    run(args.folder.resolve(),args.recipe.resolve())
