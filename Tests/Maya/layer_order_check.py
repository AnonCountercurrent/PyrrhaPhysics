import json
from maya import cmds
from fixture import run, expect_error


def setup(distance=2., count=5):
    from pyrrha_physics import scene
    from physical import grid
    cmds.file(new=True,force=True)
    cmds.currentUnit(linear="cm",time="ntsc")
    cmds.playbackOptions(minTime=0,maxTime=12)
    cmds.currentTime(0)
    pair = []
    for name,mm,h in (("inside",0.,1.),("outside",distance,.6)):
        g = grid(count,count,name,0.,1.0)
        cmds.setAttr(g+".translateX",-.5*(count-1))
        cmds.setAttr(g+".translateZ",-.5*(count-1))
        cmds.setKeyframe(g+".translateY",time=0,value=mm*.1)
        cmds.setKeyframe(g+".translateY",time=6,value=(mm+2.)*.1)
        cmds.select(g)
        c = cmds.pyrCreateCloth()
        cmds.pyrBindRest(noFixed=True,cloth=c)
        cmds.pyrSetWeights(node=c,allVertices=True,value=1.)
        cmds.setAttr(c+".followStrength",.1)
        cmds.setAttr(c+".thicknessMm",h)
        pair.append(c)
    scene.choose(pair[0])
    cmds.currentTime(6)
    return pair


def request(op, q, **extra):
    return cmds.pyrLayerOrder(op,json.dumps(dict(q,**extra)))


def response(q, region):
    token = request("start",q,region=region)
    for _ in range(10000):
        reply = cmds.pyrLayerOrder("poll",token)
        if reply!="running":
            return json.loads(reply)
    raise RuntimeError("Unfinished region check")


def test(project):
    from pyrrha_physics import layer_capture
    from layer_task import files
    for distance in (2.,-2.,.8,.71):
        a,b = setup(distance)
        def state():
            return (cmds.currentTime(q=True),cmds.ls(sl=True,long=True),cmds.file(q=True,modified=True),
                    cmds.undoInfo(q=True,undoName=True),cmds.undoInfo(q=True,redoName=True),
                    sorted(cmds.ls(uuid=True)),files(project))
        before = state()
        report = layer_capture.inspect(a,b)
        data = json.loads(cmds.pyrInspectLayers(a,b,orderStamp=True))
        assert report==data["report"] and report["clear"]==(abs(distance)>.8)
        inner,outer = report["members"]
        assert not report["colliders"] and inner["start"]==0
        q = dict(first=a,second=b,stamp=data["stamp"],inner=inner["clothId"])
        assert request("verify",q)
        region = dict(centerMm=[1.,0.,1.5],normal=[0.,1.,0.],halfLengthMm=8.,offsetMm=3.)
        r = response(q,region)
        assert r["state"]==("ordered" if distance>0 else "reversed") and r["valid"]==5
        assert r["u"]==[1,0,0] and r["v"]==[0,0,-1]
        assert all(abs(line["deltaMm"]-distance)<1.e-6 for line in r["lines"])
        assert response(q,dict(region,normal=[0,-1,0]))["state"]!=r["state"]
        assert response(dict(q,inner=outer["clothId"]),region)["state"]!=r["state"]
        hit = r["lines"][0]
        def focus(key):
            return dict(hit[key]["hits"][0],id=hit[key]["id"])
        located = json.loads(request("locate",q,insideHit=focus("inner"),outsideHit=focus("outer")))
        assert located==[focus(key)["face"] for key in ("inner","outer")]
        [face] = json.loads(request("faces",q,polygon=located[0],path=inner["source"]))
        assert face["face"]==located[0] and face["vertices"]==focus("inner")["vertices"]
        assert abs(face["centerMm"][1])<1.e-10
        invalid = dict(focus("outer"),vertices=[1,1,1])
        expect_error(lambda: request("locate",q,insideHit=focus("inner"),outsideHit=invalid))
        expect_error(lambda: request("faces",q,polygon=0,path=outer["result"]))
        expect_error(lambda: response(q,dict(region,axis=[0,1,0])))
        expect_error(lambda: request("start",q,inner="unknown",region=region))
        ticket = request("start",q,region=region)
        cmds.pyrLayerOrder("cancel",ticket)
        expect_error(lambda: cmds.pyrLayerOrder("poll",ticket))
        assert before==state()
        cmds.setKeyframe("outside.translateY",time=0,value=.42)
        expect_error(lambda: request("verify",q))
        assert cmds.currentTime(q=True)==6
    print("Layer order, filtered hits, start identity and cancellation passed")


if __name__ == "__main__":
    run(test)
