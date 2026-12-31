"""Show a live preview decision next to the verified package."""
from maya import cmds

from . import map_material, map_report
from .fit_dialog import ERRORS, info
from .i18n import tr
from .pose_report import label
from .widgets import button


def compact(name):
    return name if len(name) <= 21 else name[:10]+"…"+name[-10:]


class Panel:
    def __init__(self, dialog):
        self.dialog = dialog
        self.controller = dialog.controller
        self.task = self.controller.material
        self.hint = info()
        self.action = button("核对预览材质", self.submit)
        self.action.setToolTip("先比较全部预览帧与已烘焙的面角方向，再单独确认材质。")
        self.approval = self.ref = None
        self.note = ""

    def discard(self):
        self.ref = self.approval = None
        if not self.controller.active and self.task.approval:
            self.controller.release_material()

    def submit(self):
        dialog = self.dialog
        try:
            dialog.error = ""
            if not dialog._same() or not self.controller.maps.ready() or self.ref != self.controller.maps.ref:
                raise ValueError(tr("请先复核所选连续贴图。"))
            if self.approval:
                self.controller.install_material(self.approval)
            else:
                self.controller.check_material(self.ref)
        except ERRORS as exc:
            dialog.fail(exc)

    def refresh(self, ready, doc):
        self.ref = self.approval = None
        self.note = ""
        self.hint.setToolTip("")
        self.hint.setVisible(ready)
        self.action.setVisible(ready)
        self.action.setEnabled(False)
        if not ready:
            return
        ref = self.controller.maps.ref
        self.action.setText(tr("核对预览材质"))
        try:
            shape, reader = map_report.scene_match(doc)
            linked = map_material.attached(reader)
            if linked:
                same = (cmds.getAttr(linked+".pyrrhaMapId") == ref.id
                        and cmds.getAttr(linked+".pyrrhaMapSha256") == ref.stamp)
                if not cmds.sets(shape, isMember=linked):
                    self.note = tr("预览的材质分配已改变，请检查着色组。")
                    self.hint.setText(tr("保留关联  {}\n不会覆盖修改后的材质。").format(linked))
                else:
                    self.note = tr("已连接本组预览材质。") if same else tr("此预览已关联另一组材质。")
                    self.hint.setText(tr("着色组  {}\n可在视口按 6 查看纹理。仅整帧有对应贴图。").format(linked))
                self.action.hide()
                return
            shape, _, _ = map_material.target(doc)
            now = cmds.currentTime(q=True)
            frame = int((now-doc["firstFrame"]+1.e-8)//1)+doc["firstFrame"]
            self.ref = ref
            self.hint.setToolTip(shape+"\nUV  "+doc["template"]["uvSet"])
            self.action.setEnabled(True)
            if self.task.ref == ref and self.task.reviewed():
                self.approval = self.task.approval
                values = self.task.proof["capture"]
                self.action.setText(tr("确认安装预览材质"))
                self.hint.setText(
                    tr("已核对 {} 帧    ·    位置差 {:.3g} mm    ·    轴向量差 {:.3g}\n"
                    "只更换独立预览的着色组。原始网格及其材质保持不变。").format(
                        doc["count"], values["maxPointDifferenceMm"], values["maxAxisDifference"]))
                self.note = tr("{}    ·    UV {}    ·    当前 {:g} 帧 → {}\n确认后将再次核对文件，可一次撤销。").format(
                    compact(label(shape)), compact(doc["template"]["uvSet"]), now, map_report.image_number(doc, frame))
            else:
                self.hint.setText(tr("材质预览    ·    {}\n将逐帧核对现场几何与切线。检查不会更换材质。").format(
                    compact(label(shape))))
                self.note = tr("已独立复核。可打开目录，或继续核对预览材质。")
        except ERRORS as exc:
            self.note = tr("已复核文件。 {}").format(map_report.problem(str(exc)))
            self.hint.setText(tr("请在同一工程打开含原拟合预览的场景，暂停在有效帧范围内。"))
