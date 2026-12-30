"""Maya menu entry points, shared with the manager."""
from maya import cmds, mel, utils

from . import MANAGER_ICON
from .i18n import tr

MENU = "pyrrhaPhysicsMenu"
MANAGER_COMMAND = "import pyrrha_physics.menu; pyrrha_physics.menu.show()"


def show(*_):
    from . import manager
    return manager.show()


def wrap_page(*_):
    from . import scene, wrap_scene
    view = show()
    selected = wrap_scene.selected()
    owner = wrap_scene.source(selected,"cloth") if selected else None
    if owner:
        scene.choose(owner)
    view.refresh(force=True)
    view.tabs.setCurrentIndex(view.WRAP)
    if owner:
        view.wraps.choose(selected)
    elif view.nodes.get("Cloth"):
        view.wraps.begin("new")
    return view


def atlas_window(*_):
    from . import atlas_dialog
    return atlas_dialog.show()


def output_page(*_, poses=False):
    from . import scene,wrap_scene
    view = show()
    target = wrap_scene.selected()
    cloth = wrap_scene.source(target,"cloth") if target else cmds.pyrClothForSelection()
    if cloth:
        scene.choose(cloth)
    view.open_output(target or cloth, poses=poses)
    return view


def create_cloth(*_):
    from . import scene
    cloth = scene.choose(cmds.pyrCreateCloth())
    print("Pyrrha | {}".format(cloth))
    return cloth


def create_collider(*_):
    collider = cmds.pyrCreateCollider()
    print("Pyrrha | {}".format(collider))
    return collider


def stitch_page(*_):
    view = show()
    view.tabs.setCurrentIndex(view.CONSTRAINTS)
    view.constraints.stitch_mode.setChecked(True)
    view.refresh(force=True)


def create_constraint(kind, *_):
    from . import scene, tasks
    if tasks.instance().phase == "capture":
        raise RuntimeError(tr("采集完成后再创建约束。"))
    cloth = cmds.pyrClothForSelection() or scene.current()
    if not cloth:
        raise RuntimeError(tr("请选择同一件布料上的顶点。"))
    cmds.undoInfo(openChunk=True, chunkName="Create Pyrrha " + kind)
    try:
        node = cmds.pyrCreateConstraint(cloth=cloth, kind=kind)
        cmds.select(node, replace=True)
    finally:
        cmds.undoInfo(closeChunk=True)
    scene.choose(cloth)
    edit_channel(node)
    return node


def edit_channel(node):
    from . import scene
    if cmds.nodeType(node) == "pyrCloth":
        cloth = node
    else:
        found = cmds.listConnections(node + ".cloth", type="pyrCloth",
                                     source=True, destination=False) or []
        if len(found) != 1:
            raise RuntimeError(tr("请重新连接权重所属的衣件。"))
        cloth = found[0]
    view = show()
    scene.choose(cloth)
    view.refresh(force=True)
    if cmds.nodeType(node) == "pyrWrap":
        view.tabs.setCurrentIndex(view.WRAP)
        view.wraps.choose(node)
    else:
        view.tabs.setCurrentIndex(view.CONSTRAINTS)
        view.constraints.vertex_mode.setChecked(True)
        view.constraints.choose(node)
    return view


def paint_node(node):
    from . import tasks
    if tasks.instance().phase == "capture":
        raise RuntimeError(tr("请在采集结束后绘制。"))
    view = edit_channel(node)
    palette = view.wraps.palette if cmds.nodeType(node) == "pyrWrap" else view.constraints.palette
    if palette.node != node:
        raise RuntimeError(tr("权重通道已变更，请重新选择。"))
    if not palette.live:
        palette.start()


def paint_menu(parent):
    from . import scene, wrap_scene
    cmds.menu(parent, edit=True, deleteAllItems=True)
    selected = wrap_scene.selected()
    owner = wrap_scene.source(selected,"cloth") if selected else None
    cloth = owner or cmds.pyrClothForSelection() or scene.current()
    if not cloth:
        cmds.menuItem(parent=parent, label="Select a cloth", enable=False)
        return
    cmds.menuItem(parent=parent, label="Follow Input · " + cloth, command=lambda *_: paint_node(cloth))
    cmds.menuItem(parent=parent, divider=True)
    nodes = scene.constraints(cloth)
    if not nodes:
        cmds.menuItem(parent=parent, label="Create a constraint first", enable=False)
    for node in nodes:
        label = cmds.getAttr(node + ".constraintType", asString=True) + " · " + node
        target = scene.target_for(node)
        if target:
            label += " → " + target.split("|")[-1]
        cmds.menuItem(parent=parent, label=label, command=lambda *args, name=node: paint_node(name))
    targets = wrap_scene.bindings(cloth)
    if targets:
        cmds.menuItem(parent=parent, divider=True)
    for node in targets:
        mesh = wrap_scene.parent(wrap_scene.display(node)) or "?"
        label = "Wrap · {} → {}".format(node,mesh.split("|")[-1])
        cmds.menuItem(parent=parent, label=label, command=lambda *args, name=node: paint_node(name))


def select_related(role):
    from . import manager, scene
    selected = cmds.pyrClothForSelection()
    if selected:
        scene.choose(selected)
    nodes = manager.scene_nodes()
    if not nodes.get(role):
        raise RuntimeError(tr("请先选择一件布料，并检查 ") + role + tr(" 的连接。"))
    cmds.select(nodes[role], replace=True)


def validate(*_):
    view = show()
    view.tabs.setCurrentIndex(view.SIMULATION)
    return view.validate()


def install_manager_button():
    """Add the launcher without loading the plug-in or opening a workspace panel."""
    if cmds.about(batch=True) or not cmds.shelfLayout("Custom", exists=True):
        return
    # Maya only loads saved buttons into an empty shelf. Load them before appending.
    parent = cmds.setParent(query=True)
    try:
        mel.eval('loadNamedShelf("Custom")')
    finally:
        if parent:
            cmds.setParent(parent)

    # Maya renames controls when saving a shelf, but preserves the Python command.
    for child in cmds.shelfLayout("Custom", query=True, childArray=True) or []:
        button = "Custom|" + child
        if (cmds.shelfButton(button, exists=True)
                and cmds.shelfButton(button, query=True, command=True) == MANAGER_COMMAND):
            # A saved Icon Label is user data, even if it matches the old default.
            icon = cmds.shelfButton(button, query=True, image1=True)
            if icon == "pyrrhaPhysics.svg":
                cmds.shelfButton(button, edit=True, image1=MANAGER_ICON)
            return
    cmds.shelfButton(parent="Custom", label="Pyrrha Physics", annotation="Pyrrha Physics Manager",
                     image1=MANAGER_ICON, sourceType="python", command=MANAGER_COMMAND)


def install():
    if cmds.menu(MENU, exists=True):
        cmds.deleteUI(MENU, menu=True)
    menu = cmds.menu(MENU, parent="MayaWindow", label="Pyrrha", tearOff=True)
    cmds.menuItem(parent=menu, label="Physics Manager", image=MANAGER_ICON, command=show)
    cmds.menuItem(parent=menu, divider=True)
    cmds.menuItem(parent=menu, label="Create Cloth", command=create_cloth)
    cmds.menuItem(parent=menu, label="Create Collider", command=create_collider)
    create = cmds.menuItem(parent=menu, label="Create Constraint", subMenu=True)
    for kind in ("Pin", "Attach", "Grab", "Goal", "Surface", "Hold"):
        cmds.menuItem(parent=create, label=kind,
                      command=lambda *args, mode=kind.lower(): create_constraint(mode))
    cmds.menuItem(parent=create, label="Stitch…", command=stitch_page)
    cmds.menuItem(parent=menu, label="Wrap Display Mesh…", command=wrap_page)
    palette = cmds.menuItem(parent=menu, label="Paint Weights", subMenu=True)
    cmds.menu(palette, edit=True, postMenuCommand=lambda *_: paint_menu(palette))
    related = cmds.menuItem(parent=menu, label="Select Related", subMenu=True)
    for role in ("Solver", "Cloth", "Material", "Input", "Output", "Cache"):
        cmds.menuItem(parent=related, label=role, command=lambda *args, key=role: select_related(key))
    cmds.menuItem(parent=menu, label="Validate", command=validate)
    cmds.menuItem(parent=menu, label="Export Deformation…", command=output_page)
    cmds.menuItem(parent=menu, label="Bake Pose Maps…", command=lambda *_: output_page(poses=True))
    cmds.menuItem(parent=menu, label="Normal Atlas…", command=atlas_window)
    utils.executeDeferred(install_manager_button)


def remove():
    from . import manager, paint, atlas_dialog
    atlas_dialog.close()
    paint.stop()
    manager.close()
    if cmds.menu(MENU, exists=True):
        cmds.deleteUI(MENU, menu=True)
