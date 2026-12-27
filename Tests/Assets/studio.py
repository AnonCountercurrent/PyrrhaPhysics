"""Geometry primitives for the original character. Millimetres, Y up, +Z front."""
from dataclasses import dataclass

import numpy as np
from scipy.interpolate import CubicSpline
from surface_net import unit, length, dot


@dataclass
class Part:
    name: str
    group: str
    material: str
    geometry: tuple
    skin: str = ""


def ease(x,lo,hi):
    v = np.clip((x-lo)/(hi-lo),0,1)
    return v*v*(3-2*v)


def bell(t):
    return np.exp(-t*t)


def curve(points,steps):
    xyz = np.asarray(points,dtype=float)
    control = np.linspace(0,1,len(xyz))
    return CubicSpline(control,xyz,bc_type="natural")(np.linspace(0,1,steps))


def profile(rows):
    rows = np.asarray(rows,float)
    return CubicSpline(rows[:,0],rows[:,1:],bc_type="natural")


def rings(points,closed=True,reverse=False,cap=False):
    # Circumferential order runs from front to the +X side. Rows ascend.
    n,m,_ = points.shape
    a = np.arange((n-1)*m).reshape(n-1,m)
    b = np.roll(a,-1,axis=1)
    if not closed:
        a,b = a[:,:-1],b[:,:-1]
    faces = np.stack([a,b,b+m,b+m,a+m,a],axis=-1).reshape(-1,3)
    xyz = points.reshape(-1,3)
    if cap:
        assert closed
        start = len(xyz)
        ids = np.arange(m)
        bottom = np.column_stack((np.full(m,start),np.roll(ids,-1),ids))
        ids += (n-1)*m
        top = np.column_stack((np.full(m,start+1),ids,np.roll(ids,-1)))
        xyz = np.row_stack([xyz,points[0].mean(axis=0),points[-1].mean(axis=0)])
        faces = np.row_stack((faces,bottom,top))
    return xyz,faces[:,::-1] if reverse else faces


def oval(center,radii,around=32,rows=18):
    a = np.arange(around)[None,:]*(2*np.pi/around)
    b = np.linspace(-np.pi/2+.032,np.pi/2-.032,rows)[:,None]
    points = np.stack((np.cos(b)*np.sin(a),np.sin(b)+0*a,np.cos(b)*np.cos(a)),axis=-1)
    return rings(points*radii+center,cap=True)


def loft(rows,steps=64,around=64,cap=True):
    rows = np.asarray(rows,float)
    y = np.linspace(rows[0,0],rows[-1,0],steps)
    cx,cz,w,d = profile(rows)(y).T
    a = np.arange(around)*(2*np.pi/around)
    return rings(np.stack([cx[:,None]+w[:,None]*np.sin(a),y[:,None]+0*a,
                           cz[:,None]+d[:,None]*np.cos(a)],axis=-1),cap=cap)


def tube(path,radius,around=9,normal=(0,0,1),depth=1,cap=False):
    center = np.asarray(path,float)
    axis = unit(np.gradient(center,axis=0))
    front = np.broadcast_to(normal,center.shape)
    u = unit(np.cross(axis,front))
    v = unit(np.cross(u,axis))
    a = np.arange(around)*(2*np.pi/around)
    r = np.broadcast_to(radius,(len(center),))[:,None,None]
    points = center[:,None,:] + r*(u[:,None,:]*np.sin(a)[:,None]+
                                    v[:,None,:]*np.cos(a)[:,None]*depth)
    return rings(points,cap=cap)


def combine(parts):
    out,tris = [],[]
    offset = 0
    for p,t in parts:
        out.append(p)
        tris.append(t+offset)
        offset += len(p)
    return np.row_stack(out),np.row_stack(tris)


def mirror(geo):
    p,t = geo
    return p*[-1,1,1],t[:,::-1]


def orient(geo,rotation,center=(0,0,0)):
    p,t = geo
    return (p-center)@np.asarray(rotation).T+center,t


def human_materials():
    # Linear base color, specular roughness and metalness.
    return {
        "Skin": ((.53,.285,.179),.46,0),
        "Complexion": ((.53,.285,.179),.46,0),
        "Arm": ((.53,.285,.179),.46,0),
        "Nails": ((.59,.325,.232),.32,0),
        "Lip": ((.44,.156,.115),.4,0),
        "Lid": ((.44,.19,.123),.47,0),
        "Mouth": ((.065,.013,.013),.64,0),
        "Iris": ((.045,.103,.123),.21,0),
        "Eyes": ((.298,.274,.253),.29,0),
        "Pupil": ((.003,.004,.006),.145,0),
        "Brow": ((.054,.039,.034),.52,0),
        "SteelHair": ((.165,.176,.201),.46,0),
        "SilverHair": ((.358,.379,.422),.39,0),
        "PearlHair": ((.55,.576,.623),.41,0),
        "Knit": ((.016,.0155,.0167),.59,0),
        "Wool": ((.034,.036,.042),.61,0),
        "Leather": ((.018,.0185,.022),.36,0),
        "Seams": ((.010,.011,.014),.60,0),
        "Thread": ((.045,.043,.049),.55,0),
        "Buckle": ((.403,.393,.379),.28,.93),
        "Graphite": ((.103,.096,.089),.34,.88),
        "Footwear": ((.018,.013,.0125),.31,0),
        "Rubber": ((.008,.008,.009),.74,0),
    }
