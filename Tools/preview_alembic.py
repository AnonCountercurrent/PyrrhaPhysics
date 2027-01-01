"""Launch the read-only motion preview in an empty Maya GUI."""
from itertools import product
import json
import math
import os
from pathlib import Path
import sys
import traceback

from maya import cmds,utils,OpenMaya,OpenMayaUI
from maya.api import OpenMaya as om

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Source/Python"))
from pyrrha_physics._qt import QtCore
from pyrrha_sequence.package import Package,time_unit
from pyrrha_sequence.exchange import maya_path


def need(value,detail):
    if not value:
        raise ValueError(detail)


def rate():
    return om.MTime(1,om.MTime.kSeconds).asUnits(om.MTime.uiUnit())


def setup(pkg):
    cmds.currentUnit(linear="cm",time=time_unit(pkg.rate),updateAnimation=False)
    need(abs(rate()-pkg.rate)<1e-7,"This Maya session cannot reproduce the exact source frame rate")
    if cmds.upAxis(q=True,axis=True)!="y":
        cmds.upAxis(axis="y",rotateView=False)
    cmds.playbackOptions(minTime=pkg.first,maxTime=pkg.last,animationStartTime=pkg.first,
                         animationEndTime=pkg.last,playbackSpeed=1,by=1)
    cmds.loadPlugin("AbcImport",quiet=True)


def sample_ids(pkg,focus):
    n = min(16,pkg.last-pkg.first)
    return sorted(set([pkg.first,pkg.last,focus]+[
        pkg.first+round(i*(pkg.last-pkg.first)/n) for i in range(1,n)]))


class Motion:
    def __init__(self,pkg,focus):
        from alembic import Abc,AbcGeom
        from pyrrha_sequence.abc_stream import _check_times
        self.pkg = pkg
        self.path = maya_path(pkg.motion)
        self.archive = Abc.IArchive(self.path)
        top = self.archive.getTop()
        root = AbcGeom.IXform(top,"Garment")
        mesh = AbcGeom.IPolyMesh(root,"GarmentShape")
        need(top.getNumChildren()==root.getNumChildren()==1 and mesh.getNumChildren()==0,
             "Expected a single garment and its parent")
        self.shape = mesh.getSchema()
        self.parent = root.getSchema()
        self.object_space = pkg.info["space"]=="object"
        _check_times(self.shape,pkg.frames,pkg.rate)
        if self.object_space:
            _check_times(self.parent,pkg.frames,pkg.rate)
        else:
            need(self.parent.getNumSamples()==1,"Unexpected animated parent")
        self.box = om.MBoundingBox()
        self.offset = om.MVector()
        self.selector = Abc.ISampleSelector
        for t in sample_ids(pkg,focus):
            sample = self.value(t)
            need(len(sample.getPositions())==pkg.vertices,"Point count differs from the delivery")
            bounds = sample.getSelfBounds()
            lo,hi = bounds.min(),bounds.max()
            matrix = self.matrix(t)
            for xyz in product(*[(lo[i],hi[i]) for i in range(3)]):
                p = om.MPoint(*xyz)*matrix
                need(all(math.isfinite(v) for v in p),"Non-finite preview bounds")
                self.box.expand(p)

    def sample(self,schema,index):
        # In Maya 2022 both selector overloads can interpret Python integers
        # as seconds. Always pass an explicit sample time from the archive.
        seconds = float(schema.getTimeSampling().getSampleTime(index))
        return schema.getValue(self.selector(seconds))

    def value(self,t):
        return self.sample(self.shape,t-self.pkg.first)

    def matrix(self,t):
        index = t-self.pkg.first if self.object_space else 0
        value = self.sample(self.parent,index).getMatrix()
        matrix = om.MMatrix([value[r][c] for r in range(4) for c in range(4)])
        if not self.object_space:
            need(matrix.isEquivalent(om.MMatrix(),1e-9),"World-space delivery already has a parent transform")
        return matrix

    def load(self,index,count):
        before = set(cmds.ls(type="mesh",long=True) or [])
        cmds.AbcImport(self.path,mode="import")
        meshes = list(set(cmds.ls(type="mesh",long=True) or [])-before)
        need(len(meshes)==1,"Expected a single imported shape")
        mesh = meshes[0]
        # Maya 2022 can return node names for a combined type/UUID query.
        # Retain the DAG object across transform and child shape renames.
        fn = om.MFnDagNode(om.MSelectionList().add(mesh).getDependNode(0))
        name = self.pkg.role
        if self.pkg.diagnostic:
            name = "Diagnostic_"+name
        if count>1:
            name = ("Left_" if index==0 else "Right_")+name
        transform = cmds.rename(cmds.listRelatives(mesh,parent=True,fullPath=True)[0],name+"_Motion")
        if count>1:
            group = cmds.group(empty=True,name=name+"_PreviewOffset")
            cmds.parent(transform,group,relative=True)
            cmds.setAttr(group+".translate",*self.offset)
        self.mesh = fn.fullPathName()
        self.dag = om.MSelectionList().add(self.mesh).getDagPath(0)
        need(om.MFnMesh(self.dag).numVertices==self.pkg.vertices,"Unexpected imported vertex count")
        shade(self.mesh,name,index)
        self.name = name

    def measure(self,t):
        fn = om.MFnMesh(self.dag)
        pts = fn.getPoints(om.MSpace.kWorld)
        actual = self.value(t).getPositions()
        matrix = self.matrix(t)
        need(cmds.getAttr(self.mesh+".visibility") and len(pts)==len(actual)==self.pkg.vertices,
             "Missing mesh or wrong point count")
        worst = 0.0
        for i,source in enumerate(actual):
            point = om.MPoint(source[0],source[1],source[2])*matrix+self.offset
            distance = point.distanceTo(pts[i])*10
            need(math.isfinite(distance),"Non-finite point in preview")
            worst = max(worst,distance)
        need(worst<=0.001,"Wrong animation or transform at frame {} ({} mm)".format(t,worst))
        return dict(role=self.name,vertices=len(pts),offsetCm=list(self.offset),errorMm=worst)


def shade(mesh,name,index):
    color = [(0.20,0.39,0.47),(0.68,0.38,0.235)][index]
    shader = cmds.shadingNode("blinn",asShader=True,name=name+"_Matte")
    cmds.setAttr(shader+".color",*color,type="double3")
    cmds.setAttr(shader+".diffuse",0.82)
    cmds.setAttr(shader+".eccentricity",0.69)
    cmds.setAttr(shader+".specularRollOff",0.33)
    cmds.setAttr(shader+".specularColor",0.12,0.12,0.12,type="double3")
    cmds.setAttr(shader+".ambientColor",0.09,0.09,0.09,type="double3")
    group = cmds.sets(name=shader+"SG",empty=True,renderable=True,noSurfaceShader=True)
    cmds.connectAttr(shader+".outColor",group+".surfaceShader",force=True)
    cmds.sets(mesh,edit=True,forceElement=group)


def light(name,angles,amount,color):
    lamp = cmds.directionalLight(name=name,intensity=amount,rgb=color)
    parent = cmds.listRelatives(lamp,parent=True,fullPath=True)[0]
    cmds.setAttr(parent+".rotate",*angles)


def compose(motions):
    box = om.MBoundingBox()
    for m in motions:
        box.expand(m.box.min)
        box.expand(m.box.max)
    center = box.center
    angle,elevation = 14,5
    bounds = om.MBoundingBox()
    rot = om.MEulerRotation(-math.radians(elevation),math.radians(angle),0).asQuaternion()
    for xyz in product(*[(box.min[i],box.max[i]) for i in range(3)]):
        bounds.expand(om.MPoint((om.MPoint(*xyz)-center).rotateBy(rot.inverse())))
    width,height = bounds.width,bounds.height
    need(min(width,height)>0,"The preview needs nonzero screen dimensions")
    if len(motions)==2:
        shift = om.MVector(0.535*width,0,0).rotateBy(rot)
        motions[0].offset = -shift
        motions[1].offset = shift
        width *= 2.07
    for i,obj in enumerate(motions):
        obj.load(i,len(motions))
    return center,rot,angle,elevation,width,height

def camera(center,rot,angle,elevation,width,height):
    panel = "modelPanel4"
    distance = 4*max(width,height)
    camera,shape = cmds.camera(name="Delivery_View",orthographic=True)
    position = center+om.MVector(0,0,distance).rotateBy(rot)
    cmds.setAttr(camera+".translate",position.x,position.y,position.z)
    cmds.setAttr(camera+".rotate",-elevation,angle,0)
    cmds.setAttr(shape+".nearClipPlane",0.001*distance)
    cmds.setAttr(shape+".farClipPlane",4*distance)
    cmds.setAttr(shape+".centerOfInterest",distance)
    cmds.modelPanel(panel,edit=True,camera=camera)
    light("Soft_Key",(-34,-43,0),1.16,(1.0,0.96,0.9))
    light("Cool_Fill",(-5,69,0),0.30,(0.77,0.88,1.0))
    light("Rim",(-26,159,0),0.55,(0.83,0.89,1.0))
    cmds.ambientLight(name="Bounce",intensity=0.12,ambientShade=0.18)
    cmds.modelEditor(panel,edit=True,grid=False,headsUpDisplay=False,displayAppearance="smoothShaded",
                     displayLights="all",twoSidedLighting=True,manipulators=False,locators=False,joints=False,cameras=False,
                     lights=False,wireframeOnShaded=False)
    cmds.displayPref(displayGradient=False)
    cmds.displayRGBColor("background",0.085,0.105,0.13)
    for option,value in (("ssaoEnable",1),("ssaoRadius",max(height*0.026,0.05)),("ssaoAmount",0.78),
                         ("multiSampleEnable",1),("multiSampleCount",4)):
        if cmds.objExists("hardwareRenderingGlobals."+option):
            # Small deliveries can request an SSAO radius below Maya's minimum.
            cmds.setAttr("hardwareRenderingGlobals."+option,value,clamp=True)
    cmds.select(clear=True)
    cmds.setFocus(panel)
    view = OpenMayaUI.M3dView()
    OpenMayaUI.M3dView.getM3dViewFromModelPanel(panel,view)
    cmds.setAttr(shape+".orthographicWidth",1.12*max(width,height*view.portWidth()/view.portHeight()))
    return view


def capture(view,path):
    cmds.refresh(force=True)
    image = OpenMaya.MImage()
    view.readColorBuffer(image,True)
    image.writeToFile(maya_path(path.parent)+"/"+path.name,"png")
    if view.portWidth()>1300:
        image.resize(1300,max(1,round(1300*view.portHeight()/view.portWidth())),False)
        image.writeToFile(maya_path(path.parent)+"/small-"+path.name,"png")
    need(path.is_file() and path.stat().st_size>3000,"No viewport image")


def run(report,folder,test):
    year = os.environ["PYRRHA_VIEW_VERSION"]
    need(cmds.about(version=True).startswith(year),"Expected Maya " + year)
    need(not cmds.file(q=True,sceneName=True) and not cmds.ls(type="mesh"),
         "Open the preview in an empty Maya session")
    check_plugins()
    packages = [Package(os.environ["PYRRHA_VIEW_PRIMARY"])]
    if os.environ.get("PYRRHA_VIEW_SECOND"):
        packages.append(Package(os.environ["PYRRHA_VIEW_SECOND"]))
        packages[0].compare(packages[1])
    anchor = packages[0]
    requested = os.environ.get("PYRRHA_VIEW_FRAME")
    focus = anchor.preview_frame(int(requested) if requested else None)
    setup(anchor)
    motions = [Motion(pkg,focus) for pkg in packages]
    cmds.currentTime(focus)
    pose = compose(motions)
    view = camera(*pose)
    cmds.currentTime(focus)
    report.update(packages=[p.info["id"] for p in packages],version=cmds.about(version=True),
                  fps=rate(),first=cmds.playbackOptions(q=True,minTime=True),
                  last=cmds.playbackOptions(q=True,maxTime=True),samples=[])
    need((report["first"],report["last"])==(anchor.first,anchor.last),"Incorrect playback range")
    yield 650
    if test:
        # Jump out of order, including a repeated frame, just as an animator would.
        a,b = anchor.first,anchor.last
        frames = [b,a,focus,focus,a+round((b-a)*0.72),a+round((b-a)*0.80)]
        for i,t in enumerate(frames):
            cmds.currentTime(t)
            yield 115
            need(cmds.currentTime(q=True)==t,"Failed to set the requested frame")
            readings = [obj.measure(t) for obj in motions]
            report["samples"].append(dict(frame=t,meshes=readings))
            capture(view,folder/("sample-{}-{}.png".format(i,t)))
        cmds.currentTime(focus)
        for p in packages:
            p.recheck()
    check_plugins()
    report["frame"] = cmds.currentTime(q=True)
    need(report["frame"]==focus,"Unexpected preview frame")
    message = "     |     ".join("{}  {:,} vertices".format(m.name,m.pkg.vertices) for m in motions)
    cmds.inViewMessage(amg=message,pos="topCenter",fade=True,fadeStayTime=4500)


def check_plugins():
    need(not any("PyrrhaMaya" in s for s in cmds.pluginInfo(q=True,listPlugins=True) or []),
         "Run this preview without the Pyrrha Maya plug-in")


def begin():
    report = {"ok":False, "pid":os.getpid()}
    folder = Path(os.environ["PYRRHA_VIEW_SESSION"])
    test = os.environ.get("PYRRHA_VIEW_CHECK")=="1"
    work = run(report,folder,test)

    def advance():
        try:
            delay = next(work)
        except StopIteration:
            report["ok"] = True
        except Exception:
            report["detail"] = traceback.format_exc()
            cmds.warning(report["detail"])
            if not test:
                cmds.confirmDialog(title="Alembic preview",message=report["detail"].splitlines()[-1],button=["Close"])
        else:
            QtCore.QTimer.singleShot(delay,advance)
            return
        (folder/"preview.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf8")
        if test:
            QtCore.QTimer.singleShot(250, lambda: cmds.quit(force=True))

    advance()


utils.executeDeferred(begin)
