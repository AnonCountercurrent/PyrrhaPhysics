"""Retain draws and accept only two consecutive identical viewport captures."""
from lighting import capture
from sleeve_basis import require


def stable(view, folder, info, name, log):
    require(name not in info["files"], "Duplicate draw")
    passes = folder/"passes"
    passes.mkdir(exist_ok=True)
    report = []
    info.setdefault("settling", {})[name] = report
    for i in range(6):
        require((view.portWidth(), view.portHeight()) == (info["width"], info["height"]),
                "Viewport size changed")
        path = passes/(name+"-%d.png" % i)
        digest = capture(view, path)
        report.append(digest)
        if i and report[-2] == digest:
            with (folder/(name+".png")).open("xb") as stream:
                stream.write(path.read_bytes())
            info["files"][name] = digest
            return
        if i:
            log("Redraw {} pass {}".format(name, i))
        yield 55
    raise ValueError("Unstable draw "+name)
