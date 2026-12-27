"""Pack the original standing character for Maya 2022 without third-party plug-ins.

The numerical modelling step runs in ordinary CPython with NumPy, SciPy and
Pillow. The Maya importer reads only little-endian arrays inside this package.
"""
import argparse
import json
from pathlib import Path
import zipfile

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

from anatomy import extend,joints,skin_weights
from arm_normals import write_bind_normals
from belt import collider,outfit
from complexion import mapped_coordinates, maps
from details import shoes,jewellery
from hair import hair
from hands import forearm
from pattern_uv import uv_pattern
from portrait import portrait
from studio import Part,human_materials
from surface_net import quality,pairs
from trousers import trousers,lower_body


def read_mesh(path,stem):
    p = np.fromfile(path/(stem+".xyz"),"<f4").reshape(-1,3).astype(float)*1000
    t = np.fromfile(path/(stem+".tri"),"<u4").reshape(-1,3).astype(int)
    return p,t


def textile(dest,size=1024,*,maya=False):
    """Tileable 32 mm sample. Individual loops affect shading only."""
    dest.mkdir(exist_ok=True,parents=True)
    v,u = np.mgrid[:size,:size]/size
    v = 1-v
    rng = np.random.default_rng(4591)
    fuzz = gaussian_filter(rng.standard_normal((size,size)),.83,mode="wrap")
    yarn = gaussian_filter(rng.standard_normal((size,size)),[11,1.6],mode="wrap")
    x = 2*np.pi*(23*u-4*v+.018*np.sin(6*np.pi*v)+.011*np.sin(14*np.pi*u))
    y = 2*np.pi*(39*v+2*u)
    w = np.cos(x)
    loops = np.cos(y-2*w)
    height = .52*w+.15*np.cos(2*x)+.28*loops+.13*np.cos(2*x+.9*w+2*loops)
    height += .071*np.sin(5*x+y)+.25*fuzz+.54*yarn
    def slope(field,axis):
        return .5*(np.roll(field,-1,axis=axis)-np.roll(field,1,axis=axis))
    normal = np.stack((-slope(height,1),slope(height,0),.87+0*x),axis=2)
    normal /= np.linalg.norm(normal,axis=2,keepdims=True)
    roughness = np.clip(.657-.075*height+.042*fuzz,.51,.85)
    dye = np.clip(.0128+.0065*height+.0032*w+.0023*fuzz,.0037,.037)
    linear = np.uint16(np.rint(dye*65535))
    if maya:
        # Maya 2022 can decode 16-bit gray PNGs differently on Unicode paths.
        # Carry the dye in the dark part of the linear range with a 1/32 file gain.
        encoded = np.rint(linear.astype(float)*(32./257.))
        if encoded.max()>255:
            raise ValueError("Knit dye exceeds the linear range of the Maya texture")
        Image.fromarray(encoded.astype("u1")).save(dest/"Jersey_dye_x32.png")
    else:
        Image.fromarray(linear).save(dest/"Jersey_dye.png")
    maps(dest)
    for name,tex in (("Jersey_normal",.5+.5*normal),("Jersey_roughness",roughness)):
        Image.fromarray(np.uint8(np.rint(tex*255))).save(dest/(name+".png"))


def actor(source,full,closed_belt):
    yield Part("UpperBody","Figure","Skin",extend(*read_mesh(source,"body0")),"upper")
    yield Part("BeltProxy","Fitting","Leather",collider(closed_belt),"pelvis")
    if full:
        yield from portrait()
        yield from hair()
        for side in (1,-1):
            yield from forearm(side)
            yield from shoes(side)
        yield from jewellery()
        yield from trousers()
        yield from lower_body()
        yield from outfit()


def pack(path,source,full=True,closed_belt=False,pose_copy=False):
    p,t = read_mesh(source,"cloth")
    archive = np.load(source/"base.npz")
    base = archive["p"]
    if not np.array_equal(t,archive["t"]):
        raise ValueError("Inconsistent base mesh")
    uv,ids = uv_pattern(p,t,base)
    doc = dict(version=1,materials=human_materials(),joints=list(joints()),parts=[],full=full,
               poseCopy=pose_copy)
    with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        surface = None
        def write(part):
            nonlocal surface
            v,f = part.geometry
            if not np.isfinite(v).all() or f.max()>=len(v) or f.min()<0:
                raise ValueError(part.name+" has invalid geometry")
            if quality((v*.1).astype("f4").astype(float),f)[1].min()<1e-13:
                raise ValueError(part.name+" has collapsed faces")
            info = dict(name=part.name,group=part.group,material=part.material,points=len(v),triangles=len(f))
            coords = mapped_coordinates(part)
            if coords is not None:
                info["uv"] = part.name+".uv"
                z.writestr(info["uv"],coords.astype("<f4").tobytes())
            z.writestr(part.name+".cm",(v*.1).astype("<f4").tobytes())
            z.writestr(part.name+".tri",f.astype("<u4").tobytes())
            names,w = skin_weights(part,surface)
            if part.skin=="upper":
                surface = part.geometry,names,w
            info["influences"] = names
            if len(names)>1:
                z.writestr(part.name+".dq",w.astype("<f4").tobytes())
            doc["parts"].append(info)
        for part in actor(source,full,closed_belt):
            write(part)
        skin = "wardrobe" if pose_copy else ""
        if full:
            write(Part("PlainPattern","Fitting","Wool",(base,t),skin))
            write_bind_normals(z,doc["parts"])
        write(Part("Jersey","Garment","Knit",(p,t),skin))
        z.writestr("map1.uv",uv.astype("<f4").tobytes())
        z.writestr("map1.tri",ids.astype("<u4").tobytes())
        z.writestr("rim.u32",np.flatnonzero(archive["boundary"]).astype("<u4").tobytes())
        z.writestr("character.json",json.dumps(doc,indent=2))
    print("Packed",len(doc["parts"]),"shapes in",path,
          "triangles",sum(i["triangles"] for i in doc["parts"]),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("package",type=Path)
    textures = parser.add_mutually_exclusive_group()
    textures.add_argument("--textures",type=Path,help="Write linear textures with a 16-bit knit dye")
    textures.add_argument("--maya-textures",type=Path,help="Write textures for a new Maya 2022 project")
    parser.add_argument("--proxy-only",action="store_true")
    parser.add_argument("--closed-belt",action="store_true")
    parser.add_argument("--pose-copy",action="store_true")
    options = parser.parse_args()
    if options.textures or options.maya_textures:
        textile(options.maya_textures or options.textures,maya=bool(options.maya_textures))
    pack(options.package,options.source,not options.proxy_only,options.closed_belt,options.pose_copy)
