"""Pinned training maps and material-space interpolation on covered texels."""
from hashlib import sha256
import json

import numpy as np

from filter_study import check_padding
from pose_rgb import rgb
from sleeve_bank import texture
from sleeve_catalog import require
from sleeve_decode import blocks, grid, zones
from sleeve_rotation import decode,logarithm
from sleeve_training import asset, snapshot


def validate(meta, frame, shape, settings):
    require(meta["format"]=="pyrrha.pose" and meta["version"]==1 and
            meta["frame"]==frame and meta["colorSpace"]=="linear" and meta["origin"]=="upperLeft"
            and (meta["height"],meta["width"])==shape==(settings["height"],settings["width"])
            and meta["normal"]["bitsPerChannel"]==settings["bits"]==16 and
            meta["normal"]["channels"]==["tangent","negativeBitangent" if settings["invertGreen"] else "bitangent","normal"] and
            meta["risk"]["channels"]==["covered","nonPositiveZ","beyondThreshold"] and
            meta["risk"]["bitsPerChannel"]==8 and meta["stats"]["paddingRadius"]==settings["padding"]
            and meta["stats"]["contestedPadding"]==0,"Unexpected map format or layout")


def maps(data,name,s,valid):
    entry = data.entries[name]
    proof = asset(data.project,entry["verifiedMap"])
    require(texture(s,proof)==entry["maps"],"Different normal proof or map")
    folder = s.folder/"textures"/("frame-"+str(entry["frame"]))
    doc = json.loads((folder/"pose.json").read_bytes())
    validate(doc,entry["frame"],valid.shape,s.meta["texture"])
    image = rgb(folder)
    risk = rgb(folder,"risk")
    require(np.array_equal(risk[:,:,0]!=0,valid) and not risk[~valid].any(),"Unexpected coverage")
    # Padding copies the nearest valid donor. It is never a training pixel.
    plain = image.copy()
    plain[~valid] = [32768,32768,65535]
    count = check_padding(plain,image,valid,s.meta["texture"]["padding"])
    require(count==doc["stats"]["padded"],"Padding disagreement")
    require(int((risk[:,:,1]!=0).sum())==doc["stats"]["nonPositiveZ"],"Wrong orientation count")
    return image


class Field:
    def __init__(self, bank, model):
        self.names = bank.names
        self.pattern = model.rig.low.pattern
        self.model = model
        self.views = [snapshot(bank.project,bank.entries[n],bank.common,"mounted",bank.rig)
                      for n in self.names]
        self.s = s = self.views[0]
        self.lookup = grid(s)
        face,uv,_ = self.lookup
        self.valid = face>=0
        self.count = int(self.valid.sum())
        self.coverage = sha256(self.valid.tobytes()).hexdigest()
        self.green = s.meta["texture"]["invertGreen"]
        self.images = [maps(bank,name,v,self.valid) for name,v in zip(self.names,self.views)]
        self.groups,self.seams = zones(s,self.pattern)
        side,t,_ = np.array(self.pattern.tags).T
        x = np.asarray(self.pattern.points)[:,0]
        shoulder = ((side==1)&(t<=13)) | ((side==0)&(t>=11)&(x>=12))
        self.groups["shoulder"]=shoulder[s.lf]
        v = uv*np.array(face.shape[::-1])
        opp = np.linalg.norm(np.roll(v,1,axis=1)-np.roll(v,-1,axis=1),axis=2)
        self.altitude = np.abs(np.linalg.det(v[:,1:]-v[:,:1]))[:,None]/opp

    def chunks(self,rows=32):
        return blocks(self.s,self.lookup,rows)

    def regions(self,lo,b):
        result = np.einsum("ij,ijk->ik",b,self.model.regions[self.s.lf[lo]])
        require(np.all(result>=-1.e-9),"Invalid region interpolation")
        return np.maximum(0.,result)

    def masks(self,lo,b):
        zones = {key:np.einsum("ij,ij->i",b,t[lo])>=.5 for key,t in self.groups.items()}
        zones["whole"] = np.ones(len(lo),bool)
        zones["seam"] = np.any((b*self.altitude[lo]<=1.5)&self.seams[lo],axis=1)
        return zones

    def relative(self,y,x):
        data = np.stack([decode(image[y,x],self.green) for image in self.images],axis=1)
        rotations,poles = logarithm(data[:,:1,:],data)
        require(not np.any(rotations[:,0]),"Nonzero neutral delta")
        return data,rotations,poles
