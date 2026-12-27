"""Single-use asynchronous motion reviews, independent of solver and export state."""
import json
import math
from .i18n import tr
from .review_process import ReadOnlyReview
from .motion import ERRORS

_live = set()


def verify_report(source, request, result):
    """Reject an incomplete response before enabling any scene actions."""
    try:
        _verify(source,request,result)
    except ERRORS:
        raise ValueError(tr("停稳报告不完整或与当前请求不一致。")) from None


def _verify(source,request,result):
    def require(ok):
        if not ok:
            raise ValueError()
    require(isinstance(result,dict) and result.get("phase")=="complete")
    require(all(result.get(k)==v for k,v in request.items() if k!="vertices"))
    require(result.get("jobId")==source.job and result.get("fps")==source.fps
            and result.get("topologyHash")==source.topology)
    start,end,width = (request[k] for k in ("startFrame","endFrame","intervals"))
    first = start+width
    def number(v):
        return type(v) in (float,int) and math.isfinite(v) and v>=0
    def frame(t,lo):
        return type(t) is int and lo<=t<=end
    for name in ("whole","selection"):
        part = result[name]
        ids = request.get("vertices") if name=="selection" else None
        if name=="selection" and not ids:
            require(part is None)
            continue
        require(isinstance(part,dict) and part["vertices"]==(len(ids) if ids else source.count))
        require(part["windows"]==end-first+1 and 0<=part["runs"]<=part["passed"]<=part["windows"])
        runs = part["passingEnds"]
        require(len(runs)==min(part["runs"],64))
        last,total = first-2,0
        for a,b in runs:
            require(frame(a,first) and frame(b,a) and a>last+1)
            last,total = b,total+b-a+1
        require((total==part["passed"]) if part["runs"]<=64 else (total<part["passed"]))
        require((part["firstPass"] is None)==(not runs))
        if runs:
            require(frame(part["firstPass"],first) and part["firstPass"]<=runs[0][0])
        again = part["firstReturn"]
        require(again is None or (bool(runs) and frame(again,part["firstPass"]+1)))
        tail = part["tail"]
        require(isinstance(tail,dict) and tail["end"]==end and tail["passed"] is (last==end))
        require(part["twoWindows"] is (last==end and end-runs[-1][0]>=width))
        for k in ("stepP95Mm","driftP95Mm","stepP95MmPerSecond"):
            require(number(tail[k]))
        for move,lo in [(part["worst"],start+1),(part["lastOverPeak"],start+1),
                        (tail["peak"],end-width+1)]:
            if move is None:
                continue
            require(isinstance(move,dict) and frame(move["frame"],lo))
            v = move["vertex"]
            require(type(v) is int and 0<=v<source.count and (not ids or v in ids))
            require(number(move["mm"]) and number(move["mmPerSecond"]))
            require(math.isclose(move["mm"]*source.fps,move["mmPerSecond"]))
        require(part["worst"] is not None and tail["peak"] is not None)
        d = part["fromFirst"]
        require(type(d["reference"]) is int and d["reference"]==source.start)
        require(frame(d["p95Frame"],start) and number(d["maxP95Mm"]) and number(d["endP95Mm"]))
        for key in ("peak","rise","drop"):
            change = d[key]
            if key!="peak" and change is None:
                continue
            require(isinstance(change,dict) and frame(change["frame"],start))
            v = change["vertex"]
            require(type(v) is int and 0<=v<source.count and (not ids or v in ids))
            require(number(change["mm"]) and change["mm"]<=d["peak"]["mm"])
        require(d["endP95Mm"]<=d["maxP95Mm"]<=d["peak"]["mm"])
        require((part["lastOverPeak"] is not None)==(part["worst"]["mm"]>request["peakMm"]))
        require(part["worst"]["mm"]>=tail["peak"]["mm"])
        require(math.isclose(tail["stepP95Mm"]*source.fps,tail["stepP95MmPerSecond"]))
        require(tail["passed"] is (tail["stepP95Mm"]<=request["stepP95Mm"]
                                   and tail["peak"]["mm"]<=request["peakMm"]
                                   and tail["driftP95Mm"]<=request["driftP95Mm"]))


class Review(ReadOnlyReview):
    live = _live
    mode = "motion"

    def __init__(self, source, request):
        super().__init__(source)
        self.request = request

    def payload(self):
        return json.dumps(self.request,allow_nan=False,separators=(",",":")).encode("utf-8")

    def validate(self, result):
        verify_report(self.source, self.request, result)

    def describe(self, item):
        if item["phase"] == "analyzing":
            return tr("正在检查第 {} 帧，至 {} 帧").format(item["frame"],item["endFrame"])
        return super().describe(item)
