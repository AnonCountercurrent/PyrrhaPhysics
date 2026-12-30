"""Compare ordered, dense world-space samples against an independent source, in metres."""
import math


class PointCheck:
    """Streaming Euclidean errors. Keep the first failure separate from the largest error."""

    def __init__(self, tolerance_mm=.01):
        if not math.isfinite(tolerance_mm) or tolerance_mm < 0:
            raise ValueError("Invalid distance tolerance")
        self.tolerance = tolerance_mm
        self.frames = self.points = self.failures = 0
        self.first = self.worst = None
        self.sum_sq = 0.

    def add(self, frame, expected):
        actual = frame.world()
        if len(expected) != len(actual):
            raise ValueError("Wrong reference point count at frame {}".format(frame.frame))
        peak = -1. if self.worst is None else self.worst["mm"]
        for offset in range(0,len(actual),3):
            x = actual[offset]-expected[offset]
            y = actual[offset+1]-expected[offset+1]
            z = actual[offset+2]-expected[offset+2]
            sq = (x*x+y*y+z*z)*1.e6
            if not math.isfinite(sq):
                raise ValueError("Invalid reference or distance at frame {}".format(frame.frame))
            self.sum_sq += sq
            mm = math.sqrt(sq)
            if mm > peak or (self.first is None and mm > self.tolerance):
                mark = dict(frame=frame.frame, role=frame.info["role"], vertex=offset//3, mm=mm)
                if mm > peak:
                    peak, self.worst = mm, mark
                if mm > self.tolerance and self.first is None:
                    self.first = mark
            self.failures += mm > self.tolerance
        self.frames += 1
        self.points += len(actual)//3

    def result(self):
        if not self.points or not math.isfinite(self.sum_sq):
            raise ValueError("Incomplete point comparison")
        return dict(samples=self.frames, points=self.points, failures=self.failures,
                    first=self.first, worst=self.worst, rmsMm=math.sqrt(self.sum_sq/self.points),
                    toleranceMm=self.tolerance, passed=self.first is None)


def compare(sequence, start, end, expected, bind=None, tolerance_mm=.01):
    """expected(frame) returns flat world xyz. Supply (frame, flat xyz) for a bindInput if present."""
    if type(start) is not int or type(end) is not int or sequence.frames != range(start,end+1):
        raise ValueError("The requested motion range does not match the sequence")
    check = PointCheck(tolerance_mm)
    sample = sequence.bind_pose()
    if (bind is None) != (sample is None):
        raise ValueError("Missing or unexpected bindInput reference")
    if sample is not None:
        if type(bind[0]) is not int or bind[0] != sample.frame:
            raise ValueError("Wrong bindInput time")
        check.add(sample,bind[1])
    for frame in sequence.frames:
        check.add(sequence.frame(frame),expected(frame))
    return check.result()
