import hashlib
import unittest
import struct
import numpy as np

from study_trace import published_steps


def make_file():
    full = np.arange(42, dtype="<f4").reshape(7, 2, 3)
    whole = full[::3]
    h = lambda buf: hashlib.sha256(buf).hexdigest().encode("ascii")
    signature = h(whole.tobytes())
    r = dict(jobId="j", clothId="c", topologyHash="t", inputHash="i", outputHash=signature.decode(),
             startFrame=21, endFrame=23, fps=25., vertexCount=2, physics={"substeps": 3})
    raw, table = b"PYRSUB01", b""
    for i in (1, 4):
        poses = full[i:i+2]
        marks = b"".join(h(x.tobytes()) for x in poses)
        raw += poses.tobytes()+marks
        table += h(marks)
    raw += table
    payload = b"PYRSUB01"+b"".join(struct.pack("<Q", len(t))+t for t in (b"j", b"c", b"t", b"i", signature))
    payload += struct.pack("<ii", 21, 23)+struct.pack("<d", 25.)+struct.pack("<Ii", 2, 3)+table
    r["subframePositions"] = dict(schemaVersion=1, path="output/substeps.bin", bytes=len(raw),
                                  indexHash=h(payload).decode())
    return r, raw, whole, full


class InterleaveTests(unittest.TestCase):
    def test_order(self):
        doc, data, frames, all_steps = make_file()
        np.testing.assert_array_equal(published_steps(doc, data, frames), all_steps)

    def test_header_pose_mark_and_index(self):
        doc, data, frames, _ = make_file()
        for col in (0, 8, 55, 56, -129, -1):
            corrupt = bytearray(data)
            corrupt[col] ^= 1
            with self.assertRaises(ValueError):
                published_steps(doc, corrupt, frames)

    def test_binding(self):
        doc, data, frames, _ = make_file()
        for name in ("jobId", "clothId", "topologyHash", "inputHash", "outputHash"):
            with self.assertRaises(ValueError):
                published_steps(dict(doc, **{name: "x"}), data, frames)
        with self.assertRaises(ValueError):
            published_steps(doc, data, frames[::-1])
        with self.assertRaises(ValueError):
            published_steps(doc, data[:-1], frames)


if __name__ == "__main__":
    unittest.main()
