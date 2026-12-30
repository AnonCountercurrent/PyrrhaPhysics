"""Translate known failures and stream validated, per-job diagnostic tables."""
import csv
import math
from pathlib import Path
import re
from typing import NamedTuple
from .i18n import tr
from .subframes import frame_at


class Finding(NamedTuple):
    text: str
    frame: float = None
    identity: str = ""


def short_number(value):
    return "{:.6f}".format(value).rstrip("0").rstrip(".")


def single_line(message):
    first = str(message).split("\n",1)[0].strip()
    return first[:155] + ("…" if len(first)>155 else "")


def problem(message, names, start=None, end=None, substeps=None, joint=False):
    def located(text, frame, uid="", step=None):
        if not math.isfinite(frame) or (start is not None and frame < start-1e-6) or (
                end is not None and frame > end+1e-6):
            return Finding(text)
        label = tr("第 {} 帧").format(short_number(frame))
        if step is not None:
            label += tr(" · 第 {} 步").format(step)
        if uid:
            label = names.get(uid, uid[:8]) + " · " + label
        return Finding(label + "\n" + text, frame, uid)

    hit = re.search(r"Collider ([\w-]{1,64}), step (\d{1,12}) \(frame (-?\d+(?:\.\d+)?)\): (.*)", message)
    if hit:
        uid, step, value, detail = hit.groups()
        hint = single_line(detail)
        if detail.startswith("tracking error"):
            number = re.search(r"(\d+(?:\.\d+)?) mm at vertex (\d+)",detail)
            hint = (tr("顶点 {} 跟随偏差 {:.4f} mm，超过 0.5 mm。").format(number[2],float(number[1])) if number else
                    tr("跟随偏差超过 0.5 mm。")) + tr("提高跟随强度或子步数，并检查运动空间。")
        elif detail.startswith("collider self gap"):
            from .collider_check import advice
            gap = re.search(r"on faces (\d+) and (\d+) is ([\d.eE+-]+) mm, need more than ([\d.eE+-]+) mm", detail)
            if gap:
                hint = tr("代理自身面 {} 和 {} 相距 {} mm，需大于 {} mm。").format(*gap.groups()) + advice()
        elif detail.startswith("initial overlap"):
            hint = tr("初始接触距离不足，请先分开衣片与碰撞体。")
        elif re.match(r"fixed vertex \d+", detail):
            hint = tr("碰撞体运动经过固定点 {}，请调整固定范围或目标轨迹。").format(detail.split()[2])
        elif detail.startswith("insufficient clearance"):
            hint = tr("接触间隙不足。检查手部与身体之间的空间、厚度和跟随强度。")
        faces = re.search(r"cloth face (\d+), collider face (\d+)",detail)
        if faces:
            label = tr("合并网格面") if joint else tr("布料面")
            hint += tr(" {} {}，碰撞面 {}。").format(label, *faces.groups())
        return located(hint, float(value), uid, int(step))

    hit = re.search(r"(?:at|on) step (\d{1,12})\b", message)
    if hit and start is not None and substeps and substeps > 0:
        step = int(hit[1])
        if step == 0 and "Invalid CUDA world" in message:
            hint = tr("建场失败。请打开任务目录中的 engine.log，检查初始自交、布厚与碰撞间隙。")
        elif "Newton Iteration" in message and "Max Iteration" in message:
            cap = re.search(r"\(Newton limit (\d{1,4})\)", message)
            hint = (tr("牛顿迭代已达 {} 次上限。请检查抓取附近的挤压、单步位移和目标冲突。").format(cap[1])
                    if cap else tr("牛顿迭代达到上限。请增加每帧子步，并检查抓取目标附近的挤压。"))
            if cap and cap[1] == "100":
                hint += " " + tr("也可在常规起步时试用「最多 320 次迭代」。")
        elif "line search" in message.lower():
            hint = tr("线搜索未收敛。请缩小单步位移并检查接触。")
        else:
            hint = tr("解算未完成。请检查此时的运动和接触，详细原因见任务日志。")
        return located(hint, frame_at(start, step, substeps), step=step)
    if "Sag-free:" in message:
        detail = tr("无下坠反求未通过。请检查静止帧的衣形、厚度与承托。")
        if "insufficient support" in message:
            detail = tr("初始承托不足。请检查每片布的接触间隙、受力方向和固定点。")
        elif "unresolved force" in message:
            detail = tr("初始受力无法配平。请扩大实际承托区域并检查局部褶皱。")
        point = re.search(r"vertex (\d+)", message)
        if point:
            detail += tr(" · 顶点 {}").format(point[1])
        return located(detail, start) if start is not None else Finding(detail)
    initial_self = re.search(r"Initial self overlap on cloth faces (\d+) and (\d+)",message)
    if initial_self:
        detail = tr("起始帧衣服自身的面 {} 和 {} 间距不足。请在初始承托检查中定位。").format(
            *initial_self.groups())
        return located(detail, start) if start is not None else Finding(detail)
    if "Rest self-contact:" in message:
        detail = tr("静止帧有过密三角形，请在解算页点击检查并定位问题面。")
        return located(detail, start) if start is not None else Finding(detail)
    hit = re.search(r"Frame (-?\d+(?:\.\d+)?): (.*)", message)
    if hit:
        frame, reason = hit.groups()
        for uid, name in names.items():
            if reason.startswith(name + ": collider topology changed"):
                return located(tr("碰撞面索引发生变化，请保持点序和三角索引不变。"),float(frame),uid)
        if "Triangle indices changed" in reason:
            return located(tr("布料三角索引发生变化，请保持点序和拓扑不变。"),float(frame))
        return located(single_line(reason),float(frame))
    return Finding(single_line(message))


class Measure(NamedTuple):
    identity: str
    kind: str
    label: str
    value: str
    frame: float = None
    component: str = ""
    edge_vertices: tuple = ()  # Solver edge IDs do not follow Maya edge order.
    owner: int = 0  # Local to the selected version. Its partner is 1.

    @property
    def indexed(self):
        return bool(self.component or self.edge_vertices)


def number(value, nonnegative=False):
    x = float(value)
    if not math.isfinite(x) or (nonnegative and x < 0):
        raise ValueError("Non-finite or out-of-range measurement")
    return x


def millimeters(value):
    return "{:.4f} mm".format(value*1000)


def read_table(path, steps, items, on_row):
    """One row per channel per step. Yield to the GUI between bounded batches."""
    if not items or not steps:
        return
    with path.open(newline="", encoding="utf-8") as stream:
        rows = csv.DictReader(stream)
        if not rows.fieldnames or len(rows.fieldnames) != len(set(rows.fieldnames)):
            raise ValueError("Missing or duplicate report headers")
        for step in range(1,steps+1):
            for index, obj in enumerate(items):
                record = next(rows,None)
                if not record or int(record["step"]) != step or None in record:
                    raise ValueError("Incomplete or unordered report")
                on_row(step, index, obj, record)
                if (step*len(items)+index)%1024 == 0:
                    yield
        if next(rows,None) is not None:
            raise ValueError("Unexpected extra records")


_SUPPORT_FIELDS = ("hold_tangent_rms_m", "hold_tangent_max_m", "hold_tangent_vertex",
                   "hold_lift_max_m", "hold_lift_vertex")


def _support(obj, row, count, vertex_count, base):
    """Free motion of an active Hold. Older tables have no such columns."""
    if not any(name in row for name in _SUPPORT_FIELDS):
        return None
    if any(row.get(name) is None for name in _SUPPORT_FIELDS):
        raise ValueError("Incomplete support measurements")
    if not count or obj["kind"] != "hold":
        if any(row[name] for name in _SUPPORT_FIELDS):
            raise ValueError("Unexpected support measurements")
        return None

    def extreme(value, point):
        distance = number(row[value], True)
        if not distance and row[point] == "":
            return distance, ""
        vertex = int(row[point]) - base
        if not distance or vertex < 0 or (vertex_count is not None and vertex >= vertex_count):
            raise ValueError("Invalid support peak vertex")
        return distance, "vtx[{}]".format(vertex)

    rms = number(row["hold_tangent_rms_m"], True)
    side, lateral = extreme("hold_tangent_max_m", "hold_tangent_vertex")
    lift, free = extreme("hold_lift_max_m", "hold_lift_vertex")
    if rms > side*(1+1.e-9)+1.e-12:
        raise ValueError("Tangential RMS exceeds peak")
    return rms, side, lateral, lift, free


def _sample(obj, row, vertex_count, base=0):
    """Validate a drive row even when it falls outside the requested interval."""
    if row["id"] != obj["id"] or row["kind"] != obj["kind"]:
        raise ValueError("Wrong drive channel")
    count = int(row["active"])
    strength = number(row["strength"], True)
    influence = number(row["influence"], True)
    if (not 0 <= count <= obj["pointCount"] or strength > 1
            or bool(count) != bool(influence) or influence > count*strength*(1+1.e-8)):
        raise ValueError("Invalid drive strength or coverage")
    fields = ("painted_area_m2", "area_rms_m", "peak_weight")
    area = weight = area_rms = None
    if any(field in row for field in fields):
        if not all(row.get(field) is not None for field in fields):
            raise ValueError("Incomplete drive coverage")
        area = number(row["painted_area_m2"], True)
        if not count and (row["area_rms_m"] or row["peak_weight"]):
            raise ValueError("Unexpected error on an inactive drive")
    if not count:
        if any(row[field] for field in ("weighted_rms_m","max_error_m","vertex")):
            raise ValueError("Unexpected residual on an inactive drive")
        return area, count, influence, None

    vertex = int(row["vertex"]) - base
    if vertex < 0 or (vertex_count is not None and vertex >= vertex_count):
        raise ValueError("Invalid peak vertex")
    rms = number(row["weighted_rms_m"], True)
    peak = number(row["max_error_m"], True)
    if area is not None:
        weight = number(row["peak_weight"], True)
        if not 0 < weight <= 1:
            raise ValueError("Invalid peak weight")
        if area:
            area_rms = number(row["area_rms_m"], True)
        elif row["area_rms_m"]:
            raise ValueError("Area RMS without coverage")
    if max(rms, area_rms or 0.) > peak*(1+1.e-9)+1.e-12:
        raise ValueError("RMS exceeds the peak error")
    return area, count, influence, (strength, rms, peak, vertex, weight, area_rms)


def _text(obj, label, value, component):
    if label == "抓取刚度倍率":
        return "×{:.6g}".format(value)
    if label == "最多受控点":
        return "{} / {}".format(value,obj["pointCount"])
    if label == "最大有效权重和":
        return "{:.3f}".format(value)
    if label == "峰值时的通道强度":
        return "{:.5g}".format(value)
    if label == "折算静止面积":
        return "{:.3f} mm²".format(value*1.e6)
    if label in ("最坏点绘制权重","满强度最坏点权重"):
        return "{} · {:.5g}".format(component,value)
    if label == "首次解除":
        return "0"
    return millimeters(value)


def _range(doc, sub, steps, interval):
    if interval is None:
        return 1, steps
    start = doc["startFrame"]
    a,b = interval
    if (type(a) is not int or type(b) is not int or not start <= a <= b <= doc["endFrame"]
            or "initialization" in doc["physics"]):
        raise ValueError("Invalid report interval")
    return (a-start)*sub, (b-start)*sub


def report(path, doc, out, interval=None, pair=None):
    """Scan all rows. Accumulate peaks over the requested inclusive frame range."""
    p = doc["physics"]
    sub = p["substeps"]
    if type(sub) is not int or not 1 <= sub <= 128:
        raise ValueError("Invalid substeps")
    steps = (doc["endFrame"]-doc["startFrame"])*sub
    first,last = _range(doc,sub,steps,interval)
    if not steps:
        return
    folder = Path(path).parent
    contacts = p.get("colliders",[])
    drives = p.get("drives",[])
    if pair is not None:
        if doc is not pair.doc or Path(path) != pair.path:
            raise ValueError("Different joint record")
        # Shared contact extrema are not measurements of either individual garment.
        contacts = []
        folder,drives = pair.drive_table()
    entries = {}
    last_active = set()
    areas = {}
    partial = set()
    full_labels = ("满强度单点峰值","满强度高度不足峰值","满强度最坏点权重")

    def add(obj, label, value, step, low=False, component=""):
        if not first <= step <= last:
            return False
        group = entries.setdefault(obj["id"], {})
        if label not in group or (value < group[label][0] if low else value > group[label][0]):
            group[label] = (value,step,component)
            return True
        return False

    def contact(step, index, obj, r):
        if int(r["collider"]) != index:
            raise ValueError("Wrong collider index")
        add(obj, "最大跟随偏差", number(r["tracking_m"],True),step)
        add(obj, "最小可见余量", number(r["target_margin_m"]),step,True)
        add(obj, "最小代理余量", number(r["proxy_margin_m"]),step,True)

    def drive(step, index, obj, r):
        uid = obj["id"]
        vertices,base = (doc.get("vertexCount"),0) if pair is None else (obj["vertices"],obj["base"])
        area,count,influence,residual = _sample(obj,r,vertices,base)
        motion = _support(obj,r,count,vertices,base)
        if area is not None:
            if areas.setdefault(uid,area) != area:
                raise ValueError("Changing rest area in drive report")
            add(obj,"折算静止面积",area,step)
        add(obj,"最多受控点",count,step)
        add(obj,"最大有效权重和",influence,step)
        source = obj["original"] if pair is not None else obj
        if "grabStiffness" in source:
            scale = source["grabStiffness"]
            if source["kind"] != "grab" or type(scale) not in (float,int) or not 1 < scale <= 4:
                raise ValueError("Invalid grab stiffness")
            add(obj,"抓取刚度倍率",scale,step)
        if not count:
            if uid in last_active:
                last_active.remove(uid)
                add(obj,"首次解除",0,step)
            return
        last_active.add(uid)
        if not first <= step <= last:
            return
        strength,rms,peak,vertex,weight,area_rms = residual
        component = "vtx[{}]".format(vertex)
        hold = obj["kind"] == "hold"
        add(obj,"高度不足 · 最大加权均方根" if hold else "最大加权均方根误差",rms,step)
        if add(obj,"高度不足 · 单点最大值" if hold else "最大单点偏差",peak,step,component=component):
            # Keep all details at the first tied maximum, never their independent maxima.
            entries[uid]["峰值时的通道强度"] = (strength,step,component)
            if weight is not None:
                entries[uid]["最坏点绘制权重"] = (weight,step,component)
        if area_rms is not None:
            add(obj,"面积加权均方根峰值",area_rms,step)
        if motion is not None:
            side_rms,side,lateral,lift,free = motion
            add(obj,"切向位移 · 最大加权均方根",side_rms,step)
            add(obj,"切向位移 · 单点最大值",side,step,component=lateral)
            add(obj,"自由侧离面 · 单点最大值",lift,step,component=free)
        if strength < 1-1.e-6:
            partial.add(uid)
        elif add(obj,"满强度高度不足峰值" if hold else "满强度单点峰值",peak,step,component=component):
            if weight is not None:
                entries[uid]["满强度最坏点权重"] = (weight,step,component)

    if "initialization" in p:
        from .startup_report import measurements
        out.extend((yield from measurements(folder,doc)))
    yield from read_table(folder/"contact.csv",steps,contacts,contact)
    yield from read_table(folder/"drives.csv",steps,drives,drive)
    for obj in contacts + drives:
        uid = obj["id"]
        for label,(value,step,component) in entries.get(uid,{}).items():
            # When all active samples are already at full strength the two peaks coincide.
            if label in full_labels and uid not in partial:
                continue
            text = _text(obj,label,value,component)
            source = obj["original"] if pair is not None else obj
            out.append(Measure(source["id"],source.get("kind","collider"),tr(label),text,
                               frame_at(doc["startFrame"], step, sub),component,
                               owner=obj["owner"] if pair is not None else 0))
