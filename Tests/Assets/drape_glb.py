"""Pack one evaluated, dressed frame as a standalone glTF 2.0 binary.

The physical surface stays welded in Maya. Only the exported display copy
duplicates vertices at UV seams. No camera, lighting, solver or job data.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
import struct
import zipfile

import numpy as np
from PIL import Image

from arm_normals import ArmNormals, NAMES as ARM_MESHES
from surface_net import dot, length, normals, unit


def color_texture(source):
    """Encode the generator's linear RGB/grey values as glTF base color."""
    with Image.open(source) as image:
        pixels = np.asarray(image)
    color = pixels.astype(np.float32) / np.iinfo(pixels.dtype).max
    srgb = np.where(color <= .0031308, color * 12.92, 1.055 * color**(1 / 2.4) - .055)
    return png(np.round(np.clip(srgb, 0, 1) * 255).astype(np.uint8))


def png(array):
    stream = BytesIO()
    Image.fromarray(array).save(stream, format="PNG")
    return stream.getvalue()


def fabric(package, points, faces, directions):
    coords = np.frombuffer(package.read("map1.uv"), "<f4").reshape(-1, 2)
    indices = np.frombuffer(package.read("map1.tri"), "<u4").reshape(-1, 3)
    stream = np.full(len(coords), -1, int)
    stream[indices] = faces
    if (stream < 0).any() or not np.array_equal(stream[indices], faces):
        raise ValueError("Expected independent UV indices at garment seams")
    xyz = points[stream]
    n = directions[stream]
    a, b, c = indices.T
    u = coords[b].astype(float) - coords[a]
    v = coords[c].astype(float) - coords[a]
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    if (det <= 0).any():
        raise ValueError("Degenerate or reversed garment chart")
    # The original atlas and the OpenGL normal map use a positive bitangent.
    e, f = xyz[b] - xyz[a], xyz[c] - xyz[a]
    along = (e * v[:, 1:2] - f * u[:, 1:2]) / det[:, None]
    t = sum(np.column_stack([np.bincount(i, col, minlength=len(xyz))
                             for col in along.T]) for i in indices.T)
    tangent = unit(t - n * dot(n, t)[:, None])
    if np.min(length(tangent)) < .9999:
        raise ValueError("Undefined garment tangent")
    return xyz, indices, n, coords, np.column_stack((tangent, np.ones(len(tangent))))


class Model:
    def __init__(self, textures):
        self.textures = textures
        self.binary = bytearray()
        self.doc = dict(asset=dict(version="2.0", generator="PyrrhaPhysics"),
                        scene=0, scenes=[dict(name="Meridian", nodes=[])],
                        nodes=[], meshes=[], materials=[], textures=[], images=[],
                        accessors=[], bufferViews=[])

    def add(self, section, value):
        records = self.doc[section]
        records.append(value)
        return len(records) - 1

    def view(self, content, **fields):
        self.binary.extend(bytes(-len(self.binary) % 4))
        offset = len(self.binary)
        self.binary.extend(content)
        return self.add("bufferViews", dict(buffer=0, byteOffset=offset,
                                            byteLength=len(content), **fields))

    def attribute(self, values, positions=False):
        values = np.asarray(values, dtype="<f4")
        if not np.isfinite(values).all():
            raise ValueError("Non-finite vertex attribute")
        fields = {}
        if positions:
            fields = dict(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())
        return self.add("accessors", dict(type="VEC" + str(values.shape[1]),
                                          bufferView=self.view(values.tobytes(), target=34962),
                                          componentType=5126, count=len(values), **fields))

    def indices(self, values):
        small = values.max() < 65535
        data = values.astype("<u2" if small else "<u4").tobytes()
        return self.add("accessors", dict(type="SCALAR", count=values.size,
                                          componentType=5123 if small else 5125,
                                          bufferView=self.view(data, target=34963)))

    def texture(self, name, content):
        image = self.add("images", dict(name=name, mimeType="image/png",
                                         bufferView=self.view(content)))
        return dict(index=self.add("textures", dict(source=image)))

    def material(self, name, values):
        color, rough, metal = values
        pbr = dict(baseColorFactor=color + [1.], roughnessFactor=rough, metallicFactor=metal)
        mat = dict(name=name, doubleSided=True, pbrMetallicRoughness=pbr)
        stem = "Jersey" if name == "Knit" else name
        if stem in ("Complexion", "Iris", "Arm", "Jersey"):
            label = stem + "_dye"
            pbr["baseColorFactor"] = [1., 1., 1., 1.]
            pbr["baseColorTexture"] = self.texture(label, color_texture(self.textures / (label + ".png")))
        if stem in ("Complexion", "Jersey"):
            label = stem + "_roughness"
            with Image.open(self.textures / (label + ".png")) as source:
                mono = np.asarray(source.convert("L"))
            packed = np.stack([np.full_like(mono, 255), mono, np.zeros_like(mono)], axis=2)
            pbr["roughnessFactor"] = 1.
            pbr["metallicRoughnessTexture"] = self.texture(label, png(packed))
        if stem == "Jersey":
            mat["normalTexture"] = self.texture("Jersey_normal", (self.textures / "Jersey_normal.png").read_bytes())
            mat["normalTexture"]["scale"] = .84
        return self.add("materials", mat)

    def shape(self, part, source, package, material, skin_normals):
        name = part["name"]
        points = np.fromfile(source / (name + ".xyz"), "<f4").reshape(-1, 3).astype(float)
        topology = (source / (name + ".tri")).read_bytes()
        if topology != package.read(name + ".tri") or len(points) != part["points"]:
            raise ValueError("Unexpected topology in " + name)
        faces = np.frombuffer(topology, "<u4").reshape(-1, 3)
        n = normals(points, faces)
        if name in skin_normals:
            ids, directions = skin_normals[name]
            n[ids] = directions
        if np.min(length(n)) < .9999:
            raise ValueError("Undefined normal in " + name)
        uv = tangent = None
        if name == "Jersey":
            points, faces, n, uv, tangent = fabric(package, points, faces, n)
        elif part.get("uv"):
            uv = np.frombuffer(package.read(part["uv"]), "<f4").reshape(-1, 2)
        attributes = dict(POSITION=self.attribute(points, True), NORMAL=self.attribute(n))
        if uv is not None:
            if len(uv) != len(points):
                raise ValueError("Inconsistent UVs in " + name)
            attributes["TEXCOORD_0"] = self.attribute(np.column_stack((uv[:, 0], 1 - uv[:, 1])))
        if tangent is not None:
            attributes["TANGENT"] = self.attribute(tangent)
        piece = dict(indices=self.indices(faces), material=material, attributes=attributes)
        mesh = self.add("meshes", dict(name=name, primitives=[piece]))
        index = self.add("nodes", dict(name=name, mesh=mesh, extras=dict(group=part["group"])))
        self.doc["scenes"][0]["nodes"].append(index)

    def save(self, path):
        self.binary.extend(bytes(-len(self.binary) % 4))
        self.doc["buffers"] = [dict(byteLength=len(self.binary))]
        data = json.dumps(self.doc, separators=(",", ":"), allow_nan=False).encode("utf8")
        data += b" " * (-len(data) % 4)
        size = 28 + len(data) + len(self.binary)
        with path.open("xb") as stream:
            stream.write(struct.pack("<4sIII4s", b"glTF", 2, size, len(data), b"JSON"))
            stream.write(data)
            stream.write(struct.pack("<I4s", len(self.binary), b"BIN\x00"))
            stream.write(self.binary)
            assert stream.tell() == size


def export(package, source, textures, target):
    model = Model(textures)
    with zipfile.ZipFile(package) as archive:
        doc = json.loads(archive.read("character.json"))
        if not doc["full"]:
            raise ValueError("Use a complete character package")
        skin_normals = ArmNormals(archive).evaluate({
            name: np.fromfile(source / (name + ".xyz"), "<f4").reshape(-1, 3).astype(float)
            for name in ARM_MESHES})
        materials = {}
        for part in doc["parts"]:
            if part["group"] in ("Fitting", "Underlay"):
                continue
            name = part["material"]
            if name not in materials:
                materials[name] = model.material(name, doc["materials"][name])
            model.shape(part, source, archive, materials[name], skin_normals)
    model.save(target)
    print(target, len(model.doc["meshes"]), "meshes", len(model.doc["images"]), "textures")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("package", "snapshot", "textures", "glb"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    export(args.package, args.snapshot, args.textures, args.glb)
