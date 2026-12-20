"""Read a self-contained Alembic delivery. No Maya scene or Pyrrha cache is needed."""
import math
from pathlib import Path
import re

from .exchange import verified_package


def _require(value, text):
    if not value:
        raise ValueError(text)


class Package:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.info = d = verified_package(self.folder)
        self.first = d["startFrame"]
        self.last = d["endFrame"]
        self.rate = d["fps"]
        self.vertices = d["mesh"]["vertexCount"]
        self.wrap = d["target"]["kind"]=="wrap"
        self.motion = self.folder/"motion.abc"
        self.role = "Display" if self.wrap else "Simulation"
        self.diagnostic = d["source"]["backend"]=="diagnostic.offset"
        _require(d["source"]["backend"] in ("diagnostic.offset","uipc.cuda") and
                 d["target"]["kind"] in ("simulation","wrap") and d["units"]=="cm" and
                 d["upAxis"]=="Y" and d["space"] in ("object","world"),"Unsupported package")
        _require(type(self.first) is int and type(self.last) is int and
                 -2147483648<=self.first<=self.last<=2147483647 and self.last-self.first<1000000 and
                 type(self.rate) in (float,int) and math.isfinite(self.rate) and self.rate>0 and
                 type(self.vertices) is int and self.vertices>=3,"Invalid mesh dimensions or time")
        _require(all(re.fullmatch("[a-f0-9]{64}",d["source"][name])
                     for name in ("outputHash","inputHash","topologyHash")) and
                 re.fullmatch("[a-f0-9]{32}",d["sequenceId"]) and
                 re.fullmatch("[a-f0-9]{64}",d["sequenceSha256"]),"Missing source fingerprints")
        samples = d["files"]["motion.abc"]["samples"]
        _require(len(samples)==self.last-self.first+1 and
                 all(type(row["frame"]) is int and row["frame"]==self.first+i
                     for i,row in enumerate(samples)),"Wrong frame list")
        if d["bindFrame"] is not None:
            poses = d["files"]["bind.abc"]["samples"]
            _require(type(d["bindFrame"]) is int and len(poses)==1 and
                     poses[0]["frame"]==d["bindFrame"],"Wrong bind frame")

    @property
    def frames(self):
        return range(self.first,self.last+1)

    def compare(self, other):
        _require(self.info["id"]!=other.info["id"],"Choose distinct deliveries")
        keys = ("jobId","clothId","cacheId","backend","inputHash","outputHash","topologyHash")
        _require(all(self.info["source"][k]==other.info["source"][k] for k in keys),
                 "Choose two deliveries from the same mounted result")
        _require(self.frames==other.frames and self.rate==other.rate,
                 "Match the frame rates and the motion ranges")

    def preview_frame(self, frame):
        if frame is None:
            frame = (self.first+self.last)//2
        _require(type(frame) is int and frame in self.frames,"Choose a frame inside the motion range")
        return frame

    def recheck(self):
        _require(verified_package(self.folder)==self.info,"Package changed while previewing")


def time_unit(rate):
    for base,label in ((24,"23.976"),(30,"29.97"),(48,"47.952"),(60,"59.94")):
        if abs(rate-base*1000/1001)<1e-7:
            return label+"fps"
    return "{:g}fps".format(rate)
