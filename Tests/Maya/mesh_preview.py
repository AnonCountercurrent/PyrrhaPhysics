"""A read-only, unbound and animated garment with reversible face handoff."""
from maya import cmds
from inspection_fixture import run, state, tick, languages
from fixture import swatch


def test(project):
    from pyrrha_physics import scene
    from pyrrha_physics.mesh_dialog import MeshDialog
    from pyrrha_physics._qt import QtWidgets
    from pyrrha_physics.review_process import ReadOnlyReview

    transform, _ = swatch()
    cloth = cmds.pyrCreateCloth()
    scene.choose(cloth)
    cmds.currentTime(2)
    result = scene.validate()["result"]
    cmds.select(result+".f[0]")
    parent = QtWidgets.QWidget()
    dialog = MeshDialog(parent, cloth)
    dialog.show()
    dialog.take("faces")
    assert dialog.captures["faces"] == [0]
    before = state()
    dialog.submit()
    tick(lambda: dialog.task is None)
    report = dialog.report
    assert report and dialog.locate.isEnabled() and dialog.pick.isEnabled(), dialog.notice.toolTip()
    assert dialog.candidate["added"] == 3 and dialog.candidate["transitions"] == 1
    assert dialog.candidate["changed"] == [0, 1] and dialog.candidate["selected"] == [0]
    assert state() == before

    def check():
        assert dialog.report is report and dialog.task is None and state() == before
    languages(dialog, check)
    dialog.show_faces()
    assert len(cmds.ls(sl=True, fl=True)) == 2 and cmds.currentTime(q=True) == 2
    dialog.select_faces()
    assert len(cmds.ls(sl=True, fl=True)) == 2
    cmds.undo()
    assert state()[1] == before[1]
    cmds.redo()
    assert len(cmds.ls(sl=True, fl=True)) == 2
    cmds.undo()
    dialog.show_faces()
    cmds.select(transform)
    dialog.focus.restore()
    assert cmds.ls(sl=True) == [transform]
    dialog.submit()
    dialog.stop()
    tick(lambda: not ReadOnlyReview.live)
    assert dialog.report is None and not dialog.pick.isEnabled()
    dialog.submit()
    tick(lambda: dialog.task is None)
    assert dialog.report
    cmds.setKeyframe(transform+".translateY", time=dialog.source.info["start"], value=73.)
    changed = state()
    dialog.show_faces()
    assert dialog.report is None and state() == changed
    dialog.close()
    parent.close()
    tick()


if __name__ == "__main__":
    run(test)
