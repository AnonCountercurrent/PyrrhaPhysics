"""Translate known failures and stream validated, per-job diagnostic tables."""
import csv
import math
from pathlib import Path
import re
from typing import NamedTuple
from .i18n import tr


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
            hint = tr("牛顿迭代达到上限。请增加每帧子步，并检查抓取目标附近的挤压。")
        elif "line search" in message.lower():
            hint = tr("线搜索未收敛。请缩小单步位移并检查接触。")
        else:
            hint = tr("解算未完成。请检查此时的运动和接触，详细原因见任务日志。")
        return located(hint, start + step/substeps, step=step)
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


def report(path, doc, out):
    """Read companion CSVs using the immutable version's timing and object order."""
    p = doc["physics"]
    sub = p["substeps"]
    if type(sub) is not int or not 1 <= sub <= 128:
        raise ValueError("Invalid substeps")
    steps = (doc["endFrame"]-doc["startFrame"])*sub
    if not steps:
        return
    folder = Path(path).parent
    contacts = p.get("colliders",[])
    drives = p.get("drives",[])
    entries = {}
    last_active = set()

    def add(obj, label, value, step, low=False):
        key = (obj["id"], label)
        if key not in entries or (value < entries[key][0] if low else value > entries[key][0]):
            entries[key] = (value, step)

    def contact(step, index, obj, r):
        if int(r["collider"]) != index:
            raise ValueError("Wrong collider index")
        add(obj, "最大跟随偏差", number(r["tracking_m"],True),step)
        add(obj, "最小可见余量", number(r["target_margin_m"]),step,True)
        add(obj, "最小代理余量", number(r["proxy_margin_m"]),step,True)

    def drive(step, index, obj, r):
        uid = obj["id"]
        if r["id"] != uid or r["kind"] != obj["kind"]:
            raise ValueError("Wrong drive channel")
        count = int(r["active"])
        if not 0 <= count <= obj["pointCount"] or not 0 <= number(r["strength"]) <= 1:
            raise ValueError("Invalid drive strength or coverage")
        add(obj,"最多受控点",count,step)
        add(obj,"最大有效权重和",number(r["influence"],True),step)
        if count:
            last_active.add(uid)
            add(obj,"最大加权均方根误差",number(r["weighted_rms_m"],True),step)
            add(obj,"最大单点偏差",number(r["max_error_m"],True),step)
        elif uid in last_active:
            last_active.remove(uid)
            add(obj,"首次解除",0,step)

    if doc.get("schemaVersion")==8:
        from .startup_report import measurements
        out.extend((yield from measurements(folder,doc)))
    yield from read_table(folder/"contact.csv",steps,contacts,contact)
    yield from read_table(folder/"drives.csv",steps,drives,drive)
    for obj in contacts + drives:
        uid = obj["id"]
        for (key,label),(value,step) in entries.items():
            if key != uid:
                continue
            if label == "最多受控点":
                text = "{} / {}".format(value,obj["pointCount"])
            elif label == "最大有效权重和":
                text = "{:.3f}".format(value)
            elif label == "首次解除":
                text = "0"
            else:
                text = millimeters(value)
            out.append(Measure(uid,obj.get("kind","collider"),tr(label),text,doc["startFrame"]+step/sub))
