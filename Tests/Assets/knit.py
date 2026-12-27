"""Original compression knit, sculpted on the standing figure.

Modelling units are mm, world Y is up and +Z faces the viewer. The smooth
surface, shaped fabric and physical proxy have independent outputs. No
photographic data or third-party meshes are needed.
"""
import argparse
from pathlib import Path
import time

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial import cKDTree
from sampling import distribute, relax, even_altitudes, redistribute
from surface_net import (adjacency, improve, length, normals, net, project, quality, refine,
                         smooth, unit, dot)

HEM, COLLAR = 1056., 1625.
# Height / half width / depth / centre. The last rings follow the collar.
TRUNK = np.array([
    [1030,153,111,-4], [1060,150,109,-4], [1092,148,108,-5],
    [1148,145,101,-6], [1190,143,101,-7], [1240,147,104,-7],
    [1300,153,112,-8], [1350,160,118,-9], [1380,169,120,-9],
    [1418,177,121,-10], [1460,188,114,-12], [1498,204,98,-14],
    [1512,211,92,-14], [1523,203,87,-14], [1537,173,81,-14],
    [1554,124,74,-13], [1572,79,66,-10], [1581,67,62,-7],
    [1594,63,60,-5], [1612,60,58,-3], [1632,58,57,-2]])
# Height / centre / half width / depth / centre Z.
ARM = np.array([
    [1010,235,45,49,18], [1050,235,48,52,8],
    [1090,234,51,54,-3], [1125,233,51.5,55,-12],
    [1160,231,49.5,54,-19], [1190,229,47.5,51,-22],
    [1225,226,46,51,-22], [1260,225,47.5,55,-17],
    [1310,226,48.5,59,-12], [1350,224,50,62,-9],
    [1392,215,52,66,-9], [1430,210,55,71,-10],
    [1464,206,58,73,-12], [1496,201,63,75,-13], [1534,195,62,72,-13]])
torso = CubicSpline(TRUNK[:,0],TRUNK[:,1:],bc_type="natural")
arm = CubicSpline(ARM[:,0],ARM[:,1:],bc_type="natural")


def smoothstep(x,lo,hi):
    v = np.clip((x-lo)/(hi-lo),0,1)
    return v*v*(3-2*v)


def bell(t):
    return np.exp(-t*t)


def axis(y,side):
    cx,rx,rz,cz = np.moveaxis(arm(np.clip(y,1010,1534)),-1,0)
    # A small difference in elbow flexion and stance, decaying towards the
    # deltoid. Keep the collar, shoulder span and centreline centred.
    s = smoothstep(y,1440,1120)
    return cx + side*s*3.2, rx, rz, cz + side*s*8.5


def field(x,y,z):
    w,d,z0 = np.moveaxis(torso(y),-1,0)
    xx = np.sqrt(x*x+13**2)
    front = smoothstep(z-z0,0,53)
    # Smooth pectoral shelves, sternum and external oblique contours.
    chest = (bell((np.sqrt(x*x+324)-79)/84) * 11 - 2.8*bell(x/19)) * bell((y-1418)/66)
    chest += 5.4*bell((y-1383-.0018*(xx-83)**2)/24)*bell((xx-80)/88)
    chest -= 2.7*bell((y-1362-.0015*(xx-83)**2)/13)*bell((xx-80)/102)
    ribs = (2.4*bell((xx-37)/32) + 1.6*bell((xx-105)/25))*bell((y-1260)/118)
    ribs += 1.35*bell((xx-36)/38)*(bell((y-1320)/20)+bell((y-1276)/19)+bell((y-1237)/21))
    clavicle = .9*bell((y-1502-.13*xx)/11)*bell((xx-90)/87)
    back = (6*bell((xx-91)/67)-4.2*bell(xx/22))*bell((y-1428)/107)
    depth = d + (chest+ribs+clavicle)*front + back*(1-front)
    # Rounded rectangle through the ribcage, tending to an ellipse at neck.
    s = .48*bell((y-1390)/149)+.13*bell((y-1165)/107)
    power = 2+s
    trunk = ((np.abs(x/w)**power + np.abs((z-z0)/depth)**power)**(1/power)-1)*depth
    cx,rx,rz,cz = axis(y,np.sign(x))
    upper = np.maximum(0,y-1451)/78
    bicep = bell((y-1335)/76)
    local = (np.abs(x)-cx)/rx
    arm_depth = rz + bicep*(3*front*bell((local+.23)/.65)+2*(1-front))
    sleeve = (np.sqrt(local*local + ((z-cz)/arm_depth)**2 + upper**2) - 1)*rx
    # The union passes through a true saddle under each arm. Its radius
    # changes along the deltoid, so the sleeve cap has a continuous tangent.
    blend = 22 + 12*smoothstep(y,1367,1460) + 15*smoothstep(y,1455,1518)
    return np.minimum(trunk,sleeve) - .25/blend*np.maximum(blend-np.abs(trunk-sleeve),0)**2


def arm_mask(points):
    x,y,z = points.T
    spread = 165 + 13*smoothstep(y,1345,1400) + .055*(y-1400).clip(0)
    return (np.abs(x)>spread) & (y<1540)


def hemline(p):
    x,y,z = p.T
    return np.where(x>0,1112.,1125.) + (z+14)*np.sign(x)*.032


def shape_rims(p,boundary):
    q = p.copy()
    x,y,z = q.T
    for side in (1,-1):
        mask = (side*x>165)&(y<1280)
        base = np.median(y[boundary&mask])
        y[mask] += (hemline(p)-base)[mask]*smoothstep(y[mask],1240,base)
    y -= 4.8*smoothstep(y,1550,1612)*smoothstep(z,-52,65)
    return anatomy(q)


def anatomy(p):
    """Shape the deltoid, rib cage and garment ease in a relaxed stance."""
    x,y,z = p.T
    u = np.sqrt(x*x+1.)
    front = smoothstep(z,5,78)
    chest = 8.4*bell((u-86)/69)*bell((y-1413-.002*(u-73)**2)/48)
    chest += 2.65*bell((u-103)/48)*bell((y-1392)/20)
    chest += 1.24*bell((u-102)/7.2)*bell((y-1396-.011*x)/6.0)
    chest -= 2.3*bell((u-83)/79)*bell((y-1360-.0015*(u-80)**2)/14)
    chest += 3.1*bell((u-122)/60)*bell((y-1469)/65)
    chest += 1.1*bell((u-53)/32)*bell((y-1496-.15*u)/7.4)
    # Fall-off at the waist keeps the waistband and belt independent.
    core = 2.2*bell((u-45)/43)*bell((y-1266)/95)
    core += 1.5*bell((u-40)/49)*bell((y-1321)/18)
    core -= 1.6*bell((u-17)/27)*bell((y-1220)/49)
    sleeve = smoothstep(u,140,194)
    z1 = z + front*(chest+core)*smoothstep(y,1117,1195)
    z1 += 4.7*sleeve*bell((y-1451)/75)*smoothstep(z,-25,34)
    x1 = x+np.sign(x)*(5.7*bell((y-1484)/56)*smoothstep(u,193,242)
        - (3-.0019*x)*bell((y-1287)/70)*sleeve)
    y1 = y-3.15*bell((u-235)/42)*bell((y-1528)/39)
    return np.stack((x1,y1,z1),axis=1)


def shape(pitch, levels=0):
    p,faces,boundary = net(field,HEM,COLLAR,pitch,[(1,1112,165),(-1,1125,165)])
    p = smooth(p,faces,boundary,field,7)
    spacing = pitch*.94
    p,faces,boundary = distribute(p,faces,boundary,field,spacing)
    p = relax(p,faces,boundary,spacing,field)
    for _ in range(levels):
        p,faces,boundary = refine(p,faces,boundary,lambda q,b: project(q,field,b))
    if levels >= 2:
        for _ in range(2):
            improve(p,faces,boundary)
        size = element_scale(pitch)
        for limit in (1.415,1.46,1.475):
            p = even_altitudes(p,faces,boundary,1.522*size)
            p,faces,boundary = redistribute(p,faces,boundary,limit*size)
            p = project(p,field,boundary)
        p = even_altitudes(p,faces,boundary,1.522*size,steps=75)
        p = project(p,field,boundary)
    p = shape_rims(p,boundary)
    return p,faces,boundary


def element_scale(pitch):
    return max(.87,min(1.,pitch/8.23))


def describe(name,p,t):
    h,twice = quality(p,t)
    n = normals(p,t)
    outer = np.sum(dot(np.cross(p[t[:,1]]-p[t[:,0]],p[t[:,2]]-p[t[:,0]]),p[t[:,0]]-np.array([0,1340,0])))
    print(name,len(p),len(t),"area",round(twice.sum()/2e6,4),
          "altitude",np.percentile(h,[0,.01,1,50,99]).round(4),
          "short",int((h<1.05).sum()),int((h<1.5).sum()),"winding",np.sign(outer),
          "worst",p[t[h.argmin()]].mean(axis=0).round(1),flush=True)


def export(dest,name,p,t):
    (p*.001).astype("<f4").tofile(dest/(name+".xyz"))
    t.astype("<u4").tofile(dest/(name+".tri"))


def make(dest,pitch,levels):
    dest.mkdir(parents=True)
    start = time.monotonic()
    p,t,boundary = shape(pitch,levels)
    describe("base",p,t)
    np.savez(dest/"base.npz",p=p,t=t,boundary=boundary)
    from fitting import tailor,fit_proxy
    cloth,_,_,height = tailor(p,t)
    if levels>=2:
        cloth = even_altitudes(cloth,t,boundary,1.522*element_scale(pitch),60)
    describe("knit",cloth,t)
    pb,tb,_ = shape(pitch,0) if levels else (p,t,boundary)
    body = fit_proxy(pb,tb,cloth,t)
    describe("body",body,tb)
    export(dest,"cloth",cloth,t)
    export(dest,"body0",body,tb)
    print("Made",dest,"in",round(time.monotonic()-start,3),"s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dest",type=Path)
    parser.add_argument("--pitch",type=float,default=8.5)
    parser.add_argument("--levels",type=int,default=0)
    args = parser.parse_args()
    make(args.dest,args.pitch,args.levels)
