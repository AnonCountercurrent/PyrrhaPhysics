"""Companion files for explicit startup review. Never used for playback."""
import hashlib
import json
import math
import struct

from .diagnostics import Measure, millimeters, number, read_table
from .i18n import tr


def integer(value, lower=0):
    if type(value) is not int or value < lower:
        raise ValueError("Invalid startup index or count")
    return value


def scalar(value, nonnegative=True):
    if type(value) not in (float, int):
        raise ValueError("Invalid startup value")
    return number(value, nonnegative)


def reaction_y(vector):
    if not isinstance(vector,list) or len(vector)!=3:
        raise ValueError("Invalid reaction vector")
    return [scalar(v,False) for v in vector][1]


def fit_report(folder,doc,items):
    path = folder/"sag-free.json"
    if path.stat().st_size > 1024*1024:
        raise ValueError("Oversized equilibrium report")
    with path.open(encoding="utf-8") as stream:
        fit = json.load(stream)
    n = doc["vertexCount"]
    edges = integer(fit["edges"], 1)
    faces = integer(fit["triangles"], 1)
    active = integer(fit["support_normals"])
    candidates = integer(fit["candidate_normals"])
    mass = scalar(fit["mass_kg"])
    stress = scalar(fit["max_stress_N_m"])
    face = integer(fit["worst_face"], -1)
    turn = scalar(fit["max_rest_angle_shift_rad"])
    edge = integer(fit["worst_edge"], -1)
    p = doc["physics"]
    pinned = reaction_y(fit["fixed_reaction_N"])
    reactions = fit["estimated_body_reactions_N"]
    if not isinstance(reactions,list) or len(reactions)!=len(p.get("colliders",[])):
        raise ValueError("Invalid number of collider reactions")
    estimates = [reaction_y(v) for v in reactions]
    state = folder/"sag-free.bin"
    if (integer(fit["schema"])!=1 or fit["method"]!="intrinsic-stress-v1"
            or fit["inputHash"]!=doc["inputHash"] or fit["topologyHash"]!=doc["topologyHash"]
            or integer(fit["vertices"])!=n or integer(fit["fixed_vertices"])!=len(p["fixedWorldVertices"])
            or scalar(fit["gravity_y_m_s2"],False)!=p["gravityY"] or mass<=0
            or not faces<=edges<=3*faces or not active<=candidates<=n*len(p.get("colliders",[]))
            or (not 0<=face<faces if stress else face!=-1)
            or turn>=math.pi or (not 0<=edge<edges if turn else edge!=-1)
            or state.stat().st_size!=32*edges):
        raise ValueError("Invalid material state")
    digest = hashlib.sha256()
    endpoints = ()
    with state.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            digest.update(block)
            yield
        if turn:
            f.seek(32*edge)
            ids = f.read(16)
            if len(ids)!=16:
                raise ValueError("Truncated material state")
            a,b,c,d = struct.unpack("<4i",ids)
            if not (0<=a<b<n and 0<=c<d<n and len({a,b,c,d})==4):
                raise ValueError("Invalid internal hinge")
            endpoints = (a,b)
    if digest.hexdigest()!=fit["stateHash"]:
        raise ValueError("Damaged material state")
    def add(label,text,part="",pair=()):
        items.append(Measure("","startup",tr(label),text,doc["startFrame"],part,pair))
    add("衣服质量","{:.3f} g".format(1000*mass))
    mode = (tr("v2 · 正系数项隐式求解") if p["initialization"] == "sag-free-v2"
            else tr("v1 · 全部取子步起点值"))
    add("初始膜应力积分",mode)
    elapsed = scalar(fit["fit_s"])
    add("应力反求耗时","{:.3f} s".format(elapsed))
    # Early schema-1 fits included the factorization in solve_s only.
    if "factor_s" in fit or "factorization" in fit:
        factor = scalar(fit.get("factor_s"))
        if fit.get("factorization")!="multifrontal-llt" or not factor<=scalar(fit["solve_s"])<=elapsed:
            raise ValueError("Invalid equilibrium factor timing")
        add("其中矩阵分解耗时","{:.3f} s".format(factor))
    add("残余加速度 RMS","{:.4g} m/s²".format(scalar(fit["rms_residual_m_s2"])))
    add("最大膜应力范数","{:.4g} N/m".format(stress),
        "f[{}]".format(face) if stress else "")
    add("最大参考弯角偏移","{:.3f}°".format(math.degrees(turn)),pair=endpoints)
    add("承托法线数","{} / {}".format(active,candidates))
    if p["fixedWorldVertices"]:
        add("反求固定点支反力 Y","{:.5f} N".format(pinned))
    return estimates


def contact_report(folder,doc,items,estimates):
    p = doc["physics"]
    colliders = p.get("colliders",[])
    if not colliders:
        return
    kinds = [(i,kind) for kind in ("N","F") for i in range(-1,len(colliders))]
    first = [0.]*len(colliders)
    last = [0.]*len(colliders)
    def collect(step,index,pair,row):
        i,kind = pair
        if (int(row["collider"])!=i or row["kind"]!=kind or
                any(int(row[k])<0 for k in ("PT","EE","PE","PP"))):
            raise ValueError("Unexpected contact gradient block")
        for k in ("fx_N","fz_N","tx_Nm","ty_Nm","tz_Nm"):
            number(row[k])
        force = number(row["fy_N"])
        if i>=0:
            if step==1:
                first[i] += force
            if step==p["substeps"]:
                last[i] += force
    yield from read_table(folder/"contact-loads.csv",p["substeps"],kinds,collect)
    start = doc["startFrame"]
    for i,obj in enumerate(colliders):
        def add(label,value,frame):
            items.append(Measure(obj["id"],"collider",tr(label),"{:.5f} N".format(value),frame))
        if estimates is not None:
            add("反求法向支反力 Y",estimates[i],start)
        add("首子步接触力 Y（末次装配）",first[i],start+1/p["substeps"])
        if p["substeps"]>1:
            add("首帧末接触力 Y（末次装配）",last[i],start+1)


def measurements(folder,doc):
    p = doc["physics"]
    count = p["substeps"]
    items = []
    estimates = None
    if p["initialization"] in ("sag-free-v1","sag-free-v2"):
        estimates = yield from fit_report(folder,doc,items)
    start = doc["startFrame"]
    records = []
    pins = set(p["fixedWorldVertices"])
    def collect(step,index,obj,row):
        v = int(row["vertex"])
        peak = number(row["free_max_m"],True)
        p95 = number(row["free_p95_m"],True)
        if not 0<=v<doc["vertexCount"] or v in pins or p95>peak:
            raise ValueError("Invalid peak vertex or displacement")
        records.append(dict(step=step,peak=peak,p95=p95,vertex=v,
                            speed=number(row["max_speed_m_s"],True),energy=number(row["kinetic_J"],True),
                            massY=number(row["com_y_offset_m"]),force=number(row["non_gravity_y_N"])))
    yield from read_table(folder/"startup.csv",count,[None],collect)
    def add(label,record,text,part=""):
        items.append(Measure("","startup",tr(label),text,start+record["step"]/count,part))
    first = records[0]
    peak = max(records,key=lambda r:r["peak"])
    high = max(records,key=lambda r:r["p95"])
    mass = max(records,key=lambda r:abs(r["massY"]))
    add("首子步动能",first,"{:.4g} J".format(first["energy"]))
    add("首子步最大速度",first,"{:.5f} m/s".format(first["speed"]))
    add("首子步非重力合力 Y",first,"{:.5f} N".format(first["force"]))
    add("首帧内最大 P95 位移",high,millimeters(high["p95"]))
    add("首帧内峰值位移",peak,millimeters(peak["peak"]),"vtx[{}]".format(peak["vertex"]))
    add("首帧内最大质心偏移 Y",mass,millimeters(mass["massY"]))
    yield from contact_report(folder,doc,items,estimates)
    return items
