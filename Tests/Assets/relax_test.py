"""Check the pre-bind garment remesher without requiring SciPy or Maya."""
import math
import struct
import subprocess
import sys


def check(program):
    def run(positions, rim=(0, 0, 0), face=(0, 1, 2), target="1.5", tail=b"", valid=True):
        data = struct.pack("<9d3I3B", *positions, *face, *rim)
        args = [program, "3", "1", "20", target, "1", ".1", ".8", ".04"]
        result = subprocess.run(args, input=data + tail, capture_output=True, timeout=10)
        if not valid:
            assert result.returncode == 1 and result.stderr and not result.stdout
            return
        assert result.returncode == 0, result.stderr
        return struct.unpack("<9d", result.stdout)

    # An acute and short altitude. All motion must stay in the original
    # plane, and opposing corrections must not drift away from the midline.
    points = (-2, 1, 4, 2, 1, 4, 0, 2, 4)
    q = run(points)
    assert q[7] - q[1] >= 1.5 and q[1] == q[4] and q[0] == -q[3] and q[6] == 0
    assert q[2::3] == (4, 4, 4)
    pinned = run(points, rim=(1, 1, 0))
    assert pinned[1] == pinned[4] == 1 and pinned[7] > 2
    assert run(points, target="0.9") == points
    assert run(points, face=(2, 1, 0)) == q
    run(points, face=(0, 0, 1), valid=False)
    run(points, face=(0, 1, 3), valid=False)
    run(points, tail=b"x", valid=False)
    run((math.inf, *points[1:]), valid=False)
    run(points, target="nan", valid=False)
    run(points, target="1.5mm", valid=False)
    run(points, target="-1", valid=False)


if __name__ == "__main__":
    check(sys.argv[1])
