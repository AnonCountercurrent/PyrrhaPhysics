"""Timing, sizes and manifest checks for optional physical substep playback."""
import re
from .i18n import tr


def frame_at(start, step, rate):
    """Use the same grid across subranges, including Maya half-tick ties."""
    return (start * rate + step) / rate if start == int(start) else start + step / rate


def storage(vertices, intervals, steps):
    # Each interval stores the intermediate poses and their checksums,
    # plus one entry in the interval table. Eight bytes identify the format.
    return 8 + intervals * ((steps - 1) * (12 * vertices + 64) + 64)


def estimate(members, steps):
    if steps < 2:
        return tr("记录子步位置至少需要每帧 2 子步。")
    total = sum(storage(m["vertices"], m["end"] - m["start"], steps) for m in members)
    return tr("子步位置另占约 {:,.2f} MiB").format(total / 1048576.)


def validate(path, doc):
    meta = doc["subframePositions"]
    steps = doc["physics"]["substeps"]
    if (doc["backend"] != "uipc.cuda" or type(steps) is not int or not 2 <= steps <= 128
            or not isinstance(meta, dict) or type(meta.get("schemaVersion")) is not int
            or type(meta.get("bytes")) is not int or not isinstance(meta.get("indexHash"), str)
            or not re.fullmatch("[0-9a-f]{64}", meta["indexHash"])):
        raise ValueError(tr("无效的子步位置记录。"))
    size = storage(doc["vertexCount"], doc["endFrame"] - doc["startFrame"], steps)
    file = path.parent / "output/substeps.bin"
    if (meta != dict(schemaVersion=1, path="output/substeps.bin", bytes=size, indexHash=meta["indexHash"])
            or file.resolve() != path.parent.resolve() / "output/substeps.bin"
            or not file.is_file() or file.stat().st_size != size):
        raise ValueError(tr("子步位置文件不完整，请重新检查缓存。"))
