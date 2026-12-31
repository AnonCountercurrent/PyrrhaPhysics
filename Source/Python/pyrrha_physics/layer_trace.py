"""Read the two independently hashed gap tables incrementally, retaining bounded plot data."""
from hashlib import sha256
import math
from typing import NamedTuple

from .i18n import tr
from .layer_result import require, _direct
from .subframes import frame_at


class Point(NamedTuple):
    step: int
    gap: float
    faces: tuple


class Series:
    def __init__(self, count):
        self.points = []
        self.stride = 1 if count <= 12000 else (count+1999)//2000
        self.minimum = None
        self.pending = []

    def add(self, point, last):
        if self.minimum is None or point.gap < self.minimum.gap:
            self.minimum = point
        self.pending.append(point)
        if len(self.pending) == self.stride or last:
            if self.stride == 1:
                self.points.append(point)
            else:
                # Preserve both extremes and endpoints in a long time range.
                group = self.pending
                picked = {group[0], min(group, key=lambda p:p.gap), max(group, key=lambda p:p.gap), group[-1]}
                self.points.extend(sorted(picked))
            self.pending.clear()


class Table:
    def __init__(self, record, dense):
        data = record.mapping
        self.path = record.group / ("substeps.csv" if dense else "layers.csv")
        self.digest = data["stepHash" if dense else "gapHash"]
        self.minimum = data["stepMinimum" if dense else "minimum"]
        self.axis = "step" if dense else "frame"
        self.begin = 0 if dense else data["startFrame"]
        self.stride = 1 if dense else record.doc["physics"]["substeps"]
        self.count = data["stepSamples"] if dense else data["endFrame"]-data["startFrame"]+1
        self.sizes = [m["faceCount"] for m in data["members"]]
        self.reverse = record.doc["layers"]["index"] == 1
        self.thickness = data["thickness"]
        self.series = Series(self.count)

    def read(self, root):
        _direct(root, self.path)
        checksum = sha256()
        with self.path.open("rb") as stream:
            header = stream.readline(128)
            require(header == (self.axis + ",gap_m,first_face,second_face\n").encode("ascii"))
            checksum.update(header)
            for i in range(self.count):
                line = stream.readline(256)
                require(line.endswith(b"\n") and len(line) < 256, tr("层间距记录中断。"))
                checksum.update(line)
                value, gap, a, b = line.split(b",")
                gap, faces = float(gap), (int(a), int(b))
                require(int(value) == i + self.begin and math.isfinite(gap) and gap >= self.thickness-.000001)
                require(all(0 <= n < size for n, size in zip(faces, self.sizes)))
                point = Point(i*self.stride, gap, faces[::-1] if self.reverse else faces)
                self.series.add(point, i+1 == self.count)
                yield point
            require(not stream.read(1) and checksum.hexdigest() == self.digest,
                    tr("层间距表摘要不符，请使用原始记录。"))
        point = self.series.minimum
        low = self.minimum
        faces = (low["firstFace"], low["secondFace"])
        require(point.step == (low[self.axis]-self.begin)*self.stride and point.gap == low["distance"]
                and point.faces == (faces[::-1] if self.reverse else faces), tr("层间距最小值与记录不符。"))


class Trace:
    def __init__(self, record):
        self.record = record
        self.start = record.doc["startFrame"]
        self.substeps = record.doc["physics"]["substeps"]
        self.last = (record.doc["endFrame"] - self.start) * self.substeps
        self.thickness = record.mapping["thickness"]
        self.frames = Table(record, False)
        self.samples = Table(record, True) if "stepHash" in record.mapping else None
        self.series = (self.samples or self.frames).series

    def frame(self, point):
        return frame_at(self.start, point.step, self.substeps)

    def validate(self):
        root = self.record.group.parent
        frames = self.frames.read(root)
        samples = self.samples.read(root) if self.samples else None
        try:
            for i, point in enumerate(samples if samples else frames):
                if samples and point.step % self.substeps == 0:
                    require(next(frames, None) == point, tr("整帧与子步记录不符。"))
                if i == 0:
                    require(point.gap == self.record.mapping["initialGap"])
                if i % 512 == 511:
                    yield i + 1
            if samples:
                require(next(frames, None) is None)
        finally:
            frames.close()
            if samples:
                samples.close()
