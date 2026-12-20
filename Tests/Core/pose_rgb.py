"""Fast NumPy decode of linear RGB fixtures. Fall back for adaptive PNG filters."""
from hashlib import sha256
import json
import struct
import zlib

import numpy as np
from pose_files import decode


def unpack_rgb(body, width, height, depth):
    assert body[:8] == b"\x89PNG\r\n\x1a\n"
    cursor, compressed = 8, bytearray()
    chunks = []
    while cursor < len(body):
        count, name = struct.unpack_from(">I4s", body, cursor)
        payload = body[cursor+8:cursor+8+count]
        crc = struct.unpack_from(">I", body, cursor+8+count)[0]
        assert crc == zlib.crc32(name+payload)
        cursor += count+12
        chunks.append(name)
        if name == b"IHDR":
            assert struct.unpack(">IIBBBBB", payload) == (width, height, depth, 2, 0, 0, 0)
        elif name == b"IDAT":
            compressed.extend(payload)
        else:
            assert name in (b"pHYs", b"IEND", b"tEXt", b"tIME"), name
    assert chunks[0] == b"IHDR" and chunks[-1] == b"IEND" and chunks.count(b"IHDR") == 1
    bpp = 3*depth//8
    scan = np.frombuffer(zlib.decompress(compressed), np.uint8).reshape(height, width*bpp+1)
    if scan[:, 0].max() > 2:
        raw = decode(body, width, height, depth)
        return np.frombuffer(raw, "<u2" if depth == 16 else "u1").reshape(height, width, 3)
    pixels = np.ascontiguousarray(scan[:, 1:]).copy().reshape(height, width, bpp)
    for i in np.flatnonzero(scan[:, 0]):
        if scan[i, 0] == 1:
            np.add.accumulate(pixels[i], axis=0, dtype=np.uint8, out=pixels[i])
        elif i:
            pixels[i] += pixels[i-1]
    return pixels.view(">u2").astype("<u2") if depth == 16 else pixels


def rgb(path, name="normal"):
    meta = json.loads((path / "pose.json").read_bytes())
    field = meta[name]
    body = (path / (name + ".png")).read_bytes()
    assert field["sha256"] == sha256(body).hexdigest()
    data = unpack_rgb(body, meta["width"], meta["height"], field["bitsPerChannel"])
    assert field["decodedSha256"] == sha256(data.tobytes()).hexdigest()
    return data
