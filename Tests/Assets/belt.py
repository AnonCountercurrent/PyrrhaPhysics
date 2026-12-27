"""Independent collision band, tailored waistband and gunmetal clasp."""
import numpy as np
from studio import Part, rings, curve, tube, combine, ease, oval, unit
from knit import torso, bell


def waist(a,y,offset=0.):
    """Polar coordinates following the round-rectangular waist of the base."""
    a,y,d = np.broadcast_arrays(a,y,offset)
    w,r,c = np.moveaxis(torso(y),-1,0)
    power = 2+.48*bell((y-1390)/149)+.13*bell((y-1165)/107)
    s,v = np.sin(a),np.cos(a)
    radius = (np.abs(s)**power+np.abs(v)**power)**(-1/power)
    return np.stack([(w+d)*s*radius,y,c+(r+d)*v*radius],axis=-1)


def ribbon(shape,angles=None):
    if angles is None:
        angles = np.arange(168)*(np.pi/84)
        closed = True
    else:
        closed = False
    y,d = np.asarray(shape).T
    return rings(waist(angles[None,:],y[:,None],d[:,None]),closed=closed)


def collider(closed=False):
    if not closed:
        return ribbon([(y,2.77) for y in np.linspace(1039,1092,9)])
    # A hem that pulls free can fold over the top of the belt. Wrap its
    # entire cross-section so it can subsequently slide over the outside.
    shape = [(y,2.77) for y in np.linspace(1091.7,1036.5,9)]
    shape += [(1035.1,4.6),(1035.1,9.2),(1036.5,11.42)]
    shape += [(y,11.42) for y in np.linspace(1043.4,1091.7,8)]
    shape += [(1093,9.2),(1093,4.6)]
    n = 168
    p,t = ribbon(shape+[shape[0]])
    return p[:-n],t%(len(p)-n)


def piping(heights,offset,width):
    a = np.linspace(0,2*np.pi,200)
    return combine(tube(waist(a,y,offset),width,8,normal=(0,1,0)) for y in heights)


def hardware():
    # A rounded rectangle, open through the middle. Side return and
    # tongue are separate solids, so the silhouette works from the side.
    guide = [[-20,1049,115],[-30,1049,114],[-33,1052,114],[-33,1078,114],
             [-30,1081,114],[25,1081,115],[29,1078,115],[29,1052,115],
             [25,1049,115],[-20,1049,115]]
    lines = []
    for i,(a,b) in enumerate(zip(guide[:-1],guide[1:])):
        n = np.array(a,dtype=float)
        m = np.array(b,dtype=float)
        high = n+.90*(m-n)
        low = n+.10*(m-n)
        last = .10*np.array(guide[i-1 if i else -2])+.90*n
        u = np.arange(7)[:,None]/7
        lines.append((1-u)**2*last+2*u*(1-u)*n+u**2*low)
        lines.append(low+u*(high-low))
    q = np.concatenate(lines)
    q[:,2] += .0018*(33**2-q[:,0]**2)
    clasp = [tube(np.row_stack([q,q[:1]]),2.34,12,depth=.85)]
    for side in (-1,1):
        path = curve([[side*6,1074,115],[side*12,1072,117],[side*15,1066,118],
                      [side*12,1059,117],[side*6,1056,115]],22)
        clasp.append(tube(path,1.32,10,cap=True))
    tongue = curve([[-32,1065,115],[-25,1065,118],[0,1065,121],[19,1065,116],[24,1065,112]],27)
    clasp.append(tube(tongue,1.45,12,cap=True))
    return combine(clasp)


def tab(a,width,y0,y1,offset,material,name):
    shape = [(y0+4,3.87),(y0+.7,4.12),(y0,offset+1.43),(y0+.5,offset+2.6),
             (y0+2,offset+3.5),(y0+5,offset+3.84),(y1-5,offset+3.84),
             (y1-2,offset+3.5),(y1-.45,offset+2.61),(y1,offset+1.4),(y1-1,3.86)]
    u = np.linspace(-1,1,14)
    y,d = np.array(shape).T
    rows = d[:,None]-.76*u**6
    points = waist((a+u*width)[None,:],y[:,None],rows)
    return Part(name,"Waist",material,rings(points,False),"pelvis")


def outfit():
    band = ribbon([(1047,2.8),(1045,3.2),(1044,4.2),(1044,6.2),(1045,7.3),
                   (1047,7.8),(1051,8),(1065,8.35),(1079,8),(1083,7.7),
                   (1084.4,7.3),(1085,6.2),(1085,4.2),(1084,3.1),(1081,2.8),
                   (1065,2.8),(1047,2.8)])
    waistband = ribbon([(1039,2.84),(1042,3.18),(1053,3.03),(1073,3.04),
                        (1089,3.65),(1091,3.65),(1092,3.41),(1092,2.90)])
    for name,material,geo in [
            ("TailoredBand","Wool",waistband),("Calfskin","Leather",band),
            ("Buckle","Buckle",hardware()),("Topstitch","Thread",piping([1047.9,1081.5],7.97,.4)),
            ("Welt","Seams",piping([1042,1090.2],3.86,.77))]:
        yield Part(name,"Waist",material,geo,"pelvis")
    yield tab(.325,.047,1043,1086,7.46,"Leather","Keeper")
    yield tab(-.31,.032,1044,1085,7.46,"Leather","ClaspReturn")
    for i,a in enumerate([.866,-.866,1.62,-1.62,2.55,-2.55,np.pi]):
        yield tab(a,.091,1035,1092,6.5,"Wool","Loop%02d"%i)
    holes = [oval(waist(a,1065,8.6),[1.95,1.95,.53],16,7) for a in (.142,.483,.677)]
    yield Part("TongueHoles","Waist","Seams",combine(holes),"pelvis")
