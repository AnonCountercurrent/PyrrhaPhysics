"""Filesystem work only. Neither Qt nor Maya may be imported on the worker thread."""
from hashlib import sha256

from .atlas_meta import plain, read, require, token
from .i18n import tr


def fingerprint(path):
    state = path.stat()
    return state.st_size, state.st_mtime_ns, state.st_dev, state.st_ino


def validate(files):
    for path, expected in files:
        require(fingerprint(path) == expected, tr("贴图包在核对期间有变，请重新复核。"))


def _check(ref, report, mailbox, stop):
    folder = ref.folder
    manifest = folder/"motion.json"
    side = manifest.with_suffix(".sha256")
    files = [(p, fingerprint(plain(ref.project, p))) for p in (manifest, side)]
    doc, _ = read(ref.project, manifest, "clipMaps", 32, ref.stamp)
    frames = doc["frames"]
    require(doc["id"] == ref.id and doc["review"] == report and len(frames) == report["count"],
            tr("贴图清单与复核记录不符。"))
    for number, row in enumerate(frames, 1):
        require(row["frame"] == report["firstFrame"]+number-1 and row["fileFrame"] == number,
                tr("贴图序号与时间不符。"))
        for key in ("normal", "risk", "deviation"):
            item = row[key]
            filename = key+(".%04d."%number)+("f32" if key == "deviation" else "png")
            require(item["path"] == filename, tr("贴图文件名无效。"))
            path = plain(ref.project, folder/filename)
            info = fingerprint(path)
            require(path.is_file() and info[0] == item["bytes"], tr("贴图文件已变化 · {}").format(filename))
            digest = sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda:stream.read(1 << 20), b""):
                    if stop.is_set():
                        return
                    digest.update(chunk)
            require(digest.hexdigest() == token(item["sha256"]), tr("贴图摘要不符 · {}").format(filename))
            files.append((path, info))
        mailbox.put(("progress", number))
    require({p for p in folder.iterdir()} == {p for p, _ in files}, tr("贴图包存在额外文件。"))
    validate(files)
    return files


def scan(ref, report, mailbox, stop):
    try:
        files = _check(ref, report, mailbox, stop)
        mailbox.put(("finished", files))
    except Exception as exc:
        mailbox.put(("failed", str(exc)))
