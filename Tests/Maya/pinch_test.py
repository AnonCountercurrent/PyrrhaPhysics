"""Differentiate collision-only lift, snap and six-frame release on measured input and output."""
from array import array
import csv

from maya import cmds

from fixture import run
import pinch_rig as rig
import single_run


def result(path):
    data = array("f")
    with (path / "output/positions.bin").open("rb") as stream:
        data.fromfile(stream, 61*575*3)
    center = [data[(f*575+277)*3:(f*575+278)*3] for f in range(61)]
    with (path / "contact.csv").open() as file:
        contacts = list(csv.DictReader(file))
    assert len(contacts) == 60*4*2
    assert min(float(r["proxy_margin_m"]) for r in contacts) > 0
    return [tuple(1000*(v-ref) for v, ref in zip(pos, center[12])) for pos in center]


def prepare():
    cloth, shape, display, pads, target = rig.build()
    pure, _ = single_run.capture(cloth)
    single_run.mount(pure, cloth)
    grab = rig.bind(cloth, shape, target)
    return cloth, shape, display, pads, grab, pure


def test(project):
    from pyrrha_physics import grip
    cloth, shape, display, pads, grab, pure = prepare()
    baseline = result(pure)
    assert abs(baseline[38][1]) < 2
    paths = []
    for snap, mid in [(True, 1.), (False, 1./12)]:
        grip.change_curve(grab, [12, 16, 38, 44], 1., snap=snap, replace=True)
        path, _ = single_run.capture(cloth)
        paths.append(path)
        key = array("f")
        with (path / "input/strengths.bin").open("rb") as stream:
            key.fromfile(stream, 241)
        assert key[152] == 1 and key[176] == 0 and abs(key[174]-mid) < 1.e-6
        with (path / "drives.csv").open() as file:
            peak = max(float(r["max_error_m"]) for r in csv.DictReader(file) if float(r["strength"]) == 1)
        actual = result(path)
        assert abs(actual[38][1]-30) < .5 and abs(actual[38][2]-15) < .5
        assert peak*1000 < 1.
    for name in ("motion", "targets", "driveWeights", "driveVertices"):
        a, b = [(p/"input"/(name+".bin")).read_bytes() for p in paths]
        assert a == b
    snap, ramp = (result(p) for p in paths)
    assert all(abs(a-b) < .1 for a,b in zip(snap[38], ramp[38]))
    assert max(abs(a-b) for a,b in zip(snap[45], ramp[45])) > .1


if __name__ == "__main__":
    run(test)
