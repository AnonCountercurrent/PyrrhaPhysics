"""Exercise both triangle domains of a quad in an isolated VP2 viewport."""
from maya import cmds, OpenMayaUI
from pyrrha_physics._qt import QtWidgets, QAction, shiboken

from fixture import output
from paint_ui import canvas, event, save
from wrap import make_target, points, properties, shape, wrapped
from wrap_contacts import body, state
from wrap_paint import setup, values


def checks(root,log):
    from pyrrha_physics import manager, menu, paint
    tr,cloth,w = setup()
    cmds.setAttr(tr+".visibility",False)
    result = wrapped(w)
    baseline = properties(result)
    floor,_ = body("Floor",31.96)
    cmds.hide(floor)
    cmds.pyrSetWrapContacts(node=w,mode="inspect",surface=floor,gapMm=1)
    state(w,"tooClose")
    cmds.select(result+".vtx[11]")
    view = menu.wrap_page()
    view.setFixedSize(320,850)
    page = view.wraps
    yield 3100
    assert page.node==w
    page.value.setValue(0)
    page.selected.click()
    assert values(w)==[1]*11+[0],page.message.text()
    state(w,"intersection")
    assert "相交" in page.state.text(),page.state.text()
    cmds.undo()
    yield 410
    assert "间隔不足" in page.state.text(),page.state.text()
    cmds.select(output()+".vtx[2]")
    page.selected.click()
    assert values(w)==[1]*12 and "核对" in page.message.text()
    page.all_points.click()
    assert sum(values(w))==0
    state(w,"clear")
    cmds.undo()
    assert sum(values(w))==12
    cmds.select(result)
    cmds.currentTime(1)
    vp,widget = canvas()
    camera = cmds.modelPanel("modelPanel4",query=True,camera=True)
    cmds.setAttr(camera+".translate",0,70,0)
    cmds.setAttr(camera+".orthographicWidth",28)
    yield 680
    parent = next(item for item in cmds.menu(menu.MENU,q=True,itemArray=True)
                  if cmds.menuItem(item,q=True,label=True)=="Paint Weights")
    menu.paint_menu(parent)
    action = next(item for item in cmds.menu(parent,q=True,itemArray=True)
                  if cmds.menuItem(item,q=True,label=True).startswith("Wrap · "+w))
    pointer = OpenMayaUI.MQtUtil.findMenuItem(action)
    shiboken.wrapInstance(int(pointer),QAction).trigger()
    yield 600
    tools = page.palette
    assert paint.current()==w and tools.live and page.state.isVisible(),page.message.text()
    tools.radius.setValue(1.05)
    tools.value.setValue(0)
    tools.hardness.setValue(1)
    cmds.setFocus("modelPanel4")
    yield 350
    log("Panel {} viewport {}x{} widget {}x{}".format(view.width(),vp.portWidth(),
         vp.portHeight(),widget.width(),widget.height()))

    def pixel(triangle,corner):
        p = points(result)
        factor = widget.width()/28
        coords = []
        for i in (0,2):
            center = sum((0.8 if v==corner else 0.1)*p[v][i] for v in triangle)
            coords.append(round((widget.width() if i==0 else widget.height())/2+center*factor))
        assert 0<=coords[0]<widget.width() and 0<=coords[1]<widget.height(),coords
        return coords

    def click(pixel):
        event(widget,"down",*pixel)
        event(widget,"up",*pixel)

    # A nonzero polygon ID makes treating a polygon as a flat triangle fail.
    counts,ids = shape(result).getTriangles()
    assert list(counts)==[2]*6
    pair = [ids[24:27],ids[27:30]]
    expected = [1]*12
    clicks = []
    for local,triangle in enumerate(pair):
        corner = next(iter(set(triangle)-set(pair[1-local])))
        at = pixel(triangle,corner)
        clicks.append(at)
        event(widget,"hover",*at)
        yield 180
        click(at)
        yield 350
        expected[corner] = 0
        log("Polygon 4, local triangle {} at {} -> vertex {} weights {}".format(
            local,at,corner,values(w)))
        assert values(w)==expected
    assert view.tabs.currentWidget().horizontalScrollBar().maximum()==0
    assert view.grab().save(str(root/"39-panel.png"))
    save(root,vp,"39-quads")
    cmds.undo()
    yield 400
    assert sum(values(w))==11
    cmds.redo()
    yield 400
    assert values(w)==expected

    tools.value.setValue(1)
    event(widget,"down",*clicks[0])
    event(widget,"drag",*clicks[1])
    yield 180
    tools.discard.click()
    event(widget,"up",*clicks[1])
    yield 350
    assert values(w)==expected
    event(widget,"down",*clicks[0])
    event(widget,"drag",*clicks[1])
    event(widget,"up",*clicks[1])
    yield 500
    assert sum(values(w))==12
    w = cmds.rename(w,"NewWrapName")
    yield 540
    assert paint.current()==page.node==w
    cmds.currentTime(3)
    yield 550
    assert "间隔不足" in page.state.text(),page.state.text()
    tools.value.setValue(0)
    shape_ids = shape(result).getTriangles()[1]
    triangle = shape_ids[6:9]
    corner = triangle[0]
    at = pixel(triangle,corner)
    click(at)
    yield 620
    assert sum(values(w))==11 and values(w)[corner]==0,values(w)
    state(w,"intersection")
    assert "相交" in page.state.text(),page.state.text()
    log("Drag, cancellation, live contact report, undo and rename passed")
    manager.close()
    yield 440
    view = manager.show()
    view.setFixedSize(320,850)
    page = view.wraps
    yield 620
    assert view.tabs.currentIndex()==view.WRAP and page.palette.live and page.node==w
    assert page.palette.radius.value()==1.05 and page.palette.value.value()==0
    # Any driving geometry change during a stroke must discard it.
    before = values(w)
    page.palette.value.setValue(1)
    event(widget,"down",*at)
    yield 120
    cmds.currentTime(2)
    event(widget,"up",*at)
    yield 680
    assert values(w)==before
    assert not paint.current(),paint.current()
    assert properties(result)==baseline
    _,more,_ = make_target("SecondDisplay")
    cmds.select(more)
    second = cmds.pyrBindWrap(cloth=cloth)
    cmds.select(wrapped(second))
    yield 580
    assert page.node==second
    page.palette.begin.click()
    yield 420
    assert paint.current()==second
    index = next(i for i in range(page.items.count()) if w in page.items.itemText(i))
    page.items.activated[int].emit(index)
    yield 540
    assert page.node==w and not paint.current(),(page.node,paint.current())
    page.palette.begin.click()
    yield 380
    assert paint.current()==w
    page.palette.finish.click()
    cmds.showHidden(tr)
    menu.paint_node(cloth)
    yield 440
    assert paint.current()==cloth and view.constraints.palette.live
    assert view.constraints.palette.radius.value()==1.05
    menu.paint_node(w)
    yield 430
    assert paint.current()==w and page.palette.live,page.message.text()
    assert values(w)==before and sum(values(second))==12
    path = (root/"GUI Test"/"display.mb").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True,type="mayaBinary")
    cmds.file(path,open=True,force=True)
    yield 620
    assert not paint.current() and values(w)==before and properties(wrapped(w))==baseline
    assert sum(values(second))==12
    assert not cmds.getAttr(cloth+".followWeights")
    log("Menu, narrow panel, interrupted stroke, switching targets and file round-trip passed")
