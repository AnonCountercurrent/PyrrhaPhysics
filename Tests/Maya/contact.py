"""Maya animation through the CUDA worker with contact and publication guards."""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
from hashlib import sha256

from maya import cmds
from fixture import height, only, output, run
from contact_records import records as check_surfaces
from physical import prepare, grid
from tasks import wait_for


def ease(step, first, last):
    t = min(1.0, max(0.0, (step-first)/(last-first)))
    return t*t*(3-2*t)


def animate(tray, rise=5.5):
    for step in range(65):
        y = 22 + rise * ease(step, 23, 40) - 10 * ease(step, 46, 54)
        cmds.setKeyframe(tray + ".translateY", time=1 + step/4, value=y,
                         inTangentType="linear", outTangentType="linear")


def make_tray():
    tray = grid(11, 11, "support", 0, 8)
    cmds.setAttr(tray + ".translateX", -24)
    cmds.setAttr(tray + ".translateZ", -20)
    animate(tray)
    cmds.currentTime(1)
    cmds.select(tray)
    return tray


def test(project):
    from pyrrha_physics import scene, tasks, worker_path
    prepare(end=17)
    tray = make_tray()
    driver = cmds.pyrCreateCollider()
    controller = tasks.instance()
    cache = only("pyrCache")
    report = {}

    def solve(expected="complete"):
        controller.start(physics=True)
        wait_for(controller, 240000)
        assert controller.phase == expected, (controller.phase, controller.message)
        root = controller.directory
        if expected == "failed":
            assert not (root / "result.json").exists()
            assert cmds.getAttr(cache + ".manifestPath") == relative
            assert abs(height(output(), 12, 348) - high) < 1e-4
        return root

    moving = solve()
    assert check_surfaces(moving) > 0
    doc = scene.result_summary(moving / "result.json", scene.validate()["clothId"])
    assert doc["schemaVersion"] == 5 and len(doc["physics"]["colliders"]) == 1
    import timing_test
    profile = timing_test.verify(moving/"result.json", doc, host=True)
    assert profile["overlapSteps"] == 48 and not profile["velocityPrediction"]
    assert not cmds.getAttr(cache + ".enabled")
    assert scene.read_json(moving / "job.json")["motion"]["shape"] == [65,121,3]
    with (moving / "contact.csv").open() as stream:
        records = list(csv.DictReader(stream))
    assert [int(row["step"]) for row in records] == list(range(1,65))
    assert min(float(r["proxy_margin_m"]) for r in records) > 0
    assert min(float(r["target_margin_m"]) for r in records) > 0
    peak = max(float(r["tracking_m"]) for r in records)
    assert 0 < peak < 0.0005
    relative = (moving / "result.json").relative_to(project).as_posix()
    cmds.pyrAttachCache(relative)
    high = height(output(),12,348)
    end = height(output(),17,348)
    assert 27.6 < high < 27.7 and 17.6 < end < 17.7, (high, end)
    report.update(high_cm=high, end_cm=end, tracking_mm=peak*1000,
                  target_margin_mm=min(float(r["target_margin_m"]) for r in records)*1000)
    controller.start(compare=True, physics=True)
    wait_for(controller)
    assert controller.fingerprint == doc["inputHash"]
    def cancel_after_contact():
        if controller.phase == "processing" and controller.completed >= 2 and not controller.cancel_pending:
            controller.cancel()

    solver = only("pyrSolver")
    cmds.setAttr(solver + ".endFrame", 64)
    controller.changed.connect(cancel_after_contact)
    try:
        cancelled = solve("cancelled")
    finally:
        controller.changed.disconnect(cancel_after_contact)
        cmds.setAttr(solver + ".endFrame", 17)
    assert not (cancelled/"result.json").exists()
    assert not (cancelled/"maya-timing.json").exists()
    with (cancelled/"contact.csv").open() as stream:
        assert next(csv.DictReader(stream))["step"] == "1"
    assert cmds.getAttr(cache + ".manifestPath") == relative
    assert abs(height(output(),12,348)-high) < 1e-4
    cmds.setAttr(driver + ".driveStrength", 1.0)
    weak = solve("failed")
    assert "tracking error" in controller.message, controller.message
    assert not (weak/"maya-timing.json").exists()
    report["weak"] = controller.message
    reader = worker_path().with_name("PyrrhaReviewWorker.exe")
    result = subprocess.run([str(reader),"contact-failure","--input",str(weak/"job.json")],
                            capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode==0,(result.stdout,result.stderr)
    event = json.loads(result.stdout.splitlines()[-1])
    failure = event["failure"]
    sample = (weak/"contact-failure.bin").read_bytes()
    assert event["recordSha256"]==sha256(sample[:-64]).hexdigest()==sample[-64:].decode()
    assert failure["message"]==report["weak"] and failure["reason"]=="tracking"
    assert failure["colliders"][failure["failedIndex"]]["trackingMm"]>.5
    assert failure["jobId"]==weak.name and not (weak/"result.json").exists()
    assert cmds.getAttr(cache+".manifestPath")==relative
    cmds.setAttr(driver + ".driveStrength", 1000)
    animate(tray, 8.2)
    conflict = solve("failed")
    assert "fixed vertex" in controller.message and "step 39" in controller.message, controller.message
    assert "固定点 0" in scene.contact_error(controller.message, controller.colliders)
    report["conflict"] = controller.message
    cmds.cutKey(tray + ".translateY", clear=True)
    cmds.setAttr(tray + ".translateY", 22)
    fixed = solve()
    with (fixed / "contact.csv").open() as stream:
        assert all(float(row["tracking_m"]) == 0 for row in csv.DictReader(stream))
    assert check_surfaces(fixed) > 0
    static_path = (fixed / "result.json").relative_to(project).as_posix()
    cmds.pyrAttachCache(static_path)
    static_height = height(output(),12,348)
    assert 22.1 < static_height < 22.2 and high > static_height + 5
    report["fixed_cm"] = static_height
    cmds.pyrAttachCache(relative)
    assert abs(height(output(),12,348) - high) < 1e-4
    controller.start(compare=True, physics=True)
    wait_for(controller)
    assert controller.fingerprint != doc["inputHash"]
    cmds.setAttr(tray + ".translateY", 30)
    overlap = solve("failed")
    for job in (moving,cancelled,fixed,conflict,overlap):
        assert not (job/"contact-failure.bin").exists()
        assert not (job/"contact-failure.part").exists()
    assert "initial overlap" in controller.message, controller.message
    report["overlap"] = controller.message
    from failure_test import inspect
    inspect((moving, cancelled, fixed, conflict, overlap, weak), event)
    print(json.dumps(report, indent=2))
    if os.environ.get("PYRRHA_KEEP_CONTACT"):
        destination = Path(os.environ["PYRRHA_KEEP_CONTACT"])
        destination.mkdir(parents=True)
        (destination / "summary.json").write_text(json.dumps(report, indent=2))
        for label, root in (("lift", moving), ("static", fixed), ("weak", weak), ("pin", conflict)):
            folder = destination / label
            folder.mkdir()
            for name in ("job.json", "result.json", "status.json", "worker.log",
                         "engine.log", "steps.csv", "contact.csv"):
                if (root / name).is_file():
                    shutil.copyfile(str(root / name), str(folder / name))


if __name__ == "__main__":
    run(test)
