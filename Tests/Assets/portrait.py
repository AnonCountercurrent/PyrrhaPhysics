"""Original adult portrait shaped in cross sections, with separate eyes and lids."""
import numpy as np
from studio import Part, profile, oval, rings, tube, curve, combine, bell, ease, orient, mirror

# Jaw and chin, cheekbones, temples and cranial vault. The front/back
# samples include the forehead slope and occipital prominence.
HEAD = profile([
    [1646,  6,  79, 67], [1649,19,88,46], [1655,30,95,24],
    [1662,40.4,95,7], [1672,51.3,91.5,-17], [1687,60,91,-46],
    [1703,63.8,90,-67], [1717,66.7,90,-81], [1737,71.5,89,-93],
    [1753,71.7,87,-98], [1766,70.6,88,-101], [1776,71,91,-102],
    [1791,72,91,-102], [1810,73,86,-98], [1829,70,76,-91],
    [1845,61,61,-77], [1858,45,43,-57], [1866,29,24,-36],
    [1870,10,5,-17], [1871.4,1.2,-5,-7]])


def mouth_line(x):
    return 1688.6 + .64*bell((np.abs(x)-5)/4) - .98*bell((np.abs(x)-18)/6) + .02*x


def expression(x,y):
    # Landmarks are deliberately not symmetric. Flatten the malar plane,
    # hollow under the zygoma, then bring the chin and muzzle forward.
    u = np.sqrt(x*x+1.2)
    c = 5.4*bell((u-43)/13.4)*bell((y-1738-.19*(u-40))/13)
    c -= 3.04*bell((u-47)/14)*bell((y-1709-.19*(u-44))/19)
    c -= 1.8*bell((u-27-.49*(y-1670))/9.5)*bell((y-1674)/15)
    c += 1.3*bell((u-45)/11)*bell((y-1684)/19)
    c += 2.4*bell(x/21)*bell((y-1661)/10)
    c -= 2.35*bell(x/14)*bell((y-1675)/5.2)
    c += 2.9*bell(x/26)*bell((y-1696)/17)
    # Eye sockets and bony brow, following the slanted outer canthus.
    eye = y - (1754+.112*(u-31))
    c -= 8.25*bell((u-32)/17.6)*bell(eye/11)
    c -= 2.1*bell((u-21)/8.4)*bell((eye+8)/11)
    c += 5.35*bell((u-30)/22)*bell((eye-12)/7.4)
    c += 1.84*bell((u-29)/16.5)*bell((eye+9)/5.4)
    c -= 1.14*bell((u-31)/15)*bell((eye+13)/3.4)
    c += 1.48*bell((u-7.2)/4.7)*bell((eye-13)/10.1)
    c -= .72*bell((u-12.2)/3.4)*bell((eye-9)/9.1)
    c += 1.05*bell((u-47)/6)*bell((eye+1)/9.4)
    # Nasal bridge, domes, alae, columella and alar sulci.
    nose = y-1710
    width = 8.8+3.1*ease(nose,22,1)
    bridge = (9+10.3*ease(nose,53,9))*ease(nose,-5,10)*ease(nose,75,47)
    c += bridge*bell(x/width)
    c += 6.34*bell((u-1.94)/7.24)*bell((nose-8.47)/7.1)
    c += 11.6*bell((u-11.9)/5.04)*bell((nose-4.81)/5.25)
    c += 6.5*bell(x/3.4)*bell((nose-1.18)/5.25)
    c -= 1.92*bell((u-17.44)/2.32)*bell((nose-4.17)/6.38)
    c -= 3.25*bell((u-8.4)/3.75)*bell((nose-1.58-.124*u)/1.92)
    c -= 1.35*bell((u-8.7)/1.86)*bell((nose-6.8)/3.81)
    c += .9*bell((u-3.85)/2.01)*bell((y-1701)/6.7)
    c -= .84*bell(x/2.64)*bell((y-1701)/5.9)
    c -= 1.0*bell((u-20+.36*(y-1700))/3.25)*bell((y-1702)/11)
    # Lip roll is part of the silhouette. Coloured surfaces follow it.
    line = y-mouth_line(x)
    c += 3.6*bell((line-3.1)/3.45)*bell(x/17.5)
    c += 3.86*bell((line+3.35)/3.71)*bell(x/16.4)
    c -= 1.74*bell(line/1.25)*bell(x/18)
    c -= 1.95*bell((u-23)/3.8)*bell((line-.72)/4.5)
    return c


def front_shape(x,y,cosine):
    width,front,back = np.moveaxis(HEAD(y),-1,0)
    half = (front-back)*.5
    fill = .36*bell((y-1731)/82) + .10*bell((y-1690)/37)
    z = (front+back)*.5+half*cosine
    z += half*fill*np.maximum(cosine,0)*(1-cosine**2)
    return z+expression(x,y)*ease(cosine,0,.63)


def skin_z(x,y):
    w = HEAD(y)[...,0]
    return front_shape(x,y,np.sqrt(np.maximum(0,1-(x/w)**2)))


def head():
    # Allocate extra rows to the features and extra columns near the nose.
    u = np.arange(324)[None,:]*(2*np.pi/324)
    a = u-.52*np.sin(u)
    y = np.r_[np.linspace(1646,1668,14,endpoint=False),
              np.linspace(1668,1777,181,endpoint=False),
              np.linspace(1777,1858,39,endpoint=False),
              np.linspace(1858,1871.2,12)][:,None]
    x = HEAD(y)[...,0]*np.sin(a)
    z = front_shape(x,y,np.cos(a))
    return rings(np.stack((x,y+0*x,z),axis=-1),cap=True)


def neck():
    a = np.arange(84)[None,:]*np.pi/42
    y = np.linspace(1561,1733,51)[:,None]
    r = 50.2-1.8*ease(y,1630,1577)+4.6*ease(y,1650,1710)
    # The shoulder mesh already continues up inside the collar. Blend into
    # it below the rim so that a lifted collar can slide over this junction.
    blend = bell((y-1622)/22)
    r -= 4.08*blend
    w = r+(1.64-1.08*blend)*bell((np.abs(np.sin(a))-.56-.003*(y-1659))/.17)*bell((y-1640)/59)
    x = w*np.sin(a)
    z = (r+.45)*np.cos(a)-4.2-.085*(y-1625)-10.0*ease(y,1620,1560)
    z += 3.3*bell(x/11)*bell((y-1644)/10)*ease(z,1,38)
    return rings(np.stack((x,y+0*x,z),axis=-1),cap=True)


def lip(t,r):
    x = 23.3*t
    u = np.abs(t)
    scale = np.maximum(.01,1-t*t)**.80
    y = mouth_line(x)+scale*r*np.where(r>0,5.9+1.58*bell((u-.26)/.151),6.86)
    return np.stack((x+0*r,y,skin_z(x,y)+.09+.17*(1-r*r)+.033*np.sin(3*x+.2*y)),axis=-1)


def mouth():
    u = np.linspace(-.998,.998,68)[None,:]
    yield "Lips","Complexion",rings(lip(u,np.linspace(-1,1,19)[:,None]),closed=False)
    p = lip(u.ravel(),np.zeros(u.size))
    p[:,2] += .13
    yield "MouthLine","Mouth",tube(p,.09+.49*(1-u.ravel()**2),around=7)
    holes = []
    for side in (1,-1):
        t = np.linspace(-1,1,16)
        x = side*(8.6+4.3*t)
        y = 1713.4+.48*t-.99*t**2
        holes.append(tube(np.stack([x,y,skin_z(x,y)+.32],axis=1),.14+1.23*(1-t*t)**.74,10))
    yield "Nostrils","Mouth",combine(holes)


def eye_line(u,side):
    return 1754.4 + 1.37*u + side*.28


def opening(u,side,top):
    height = np.maximum(.0001,1-u*u)**.83
    return eye_line(u,side)+(4.53-.74*u if top else -3.45-.55*u)*height


def lens(u,y,side):
    x = side*(31.6+14.72*u)
    z = skin_z(x,eye_line(u,side))+.54+5.26*(1-u*u)
    z = z-.036*(y-eye_line(u,side)-.62)**2
    z = np.maximum(z,skin_z(x,y)+.34)
    return np.stack((x+0*y,y+0*x,z),axis=-1)


def eye(side):
    rng = np.random.default_rng(251-side)
    u = np.linspace(-.999,.999,57)[None,:]
    r = np.linspace(0,1,13)[:,None]
    high,low = opening(u,side,True),opening(u,side,False)
    yield "Sclera","Eyes",rings(lens(u,low+(high-low)*r,side),False,side<0)
    for label,material,radius,raise_z in [("Limbus","Iris",6.04,.11),("Iris","Iris",5.68,.19),
                                          ("Pupil","Pupil",2.61,.24)]:
        x = np.linspace(-.999,.999,31)[None,:]*radius
        at = (x-.32-.18*side)/14.72
        dy = np.sqrt(np.maximum(.0001,radius**2-x*x))
        center = 1755.15+side*.28
        low,high = np.maximum(opening(at,side,False),center-dy),np.minimum(opening(at,side,True),center+dy)
        pupil = lens(at,low+(high-low)*r,side)
        pupil[:,:,2] += raise_z
        yield label,material,rings(pupil,False,side<0)
    lower = opening(u,side,False)
    for top,sign,y in [(True,1,opening(u,side,True)),(False,-1,lower)]:
        border = lens(u,y,side)[0]
        border[:,2] += .33
        height = (5.1 if top else 4.27)*(1-u*u)**.64
        yy = y+sign*r*height
        xx = side*(31.6+14.72*u)+0*yy
        z = (border[:,2]+.24)*(1-r)+(skin_z(xx,yy)-.15)*r
        z += (1.58 if top else 1.11)*np.sin(np.pi*r)**1.14*(1-u*u)
        lid = np.stack((xx,yy,z),axis=-1)
        label = "Upper" if top else "Lower"
        yield label+"Lid","Complexion",rings(lid,False,side*sign<0)
        yield label+"Line",("Brow" if top else "Lid"),tube(
            border,.15+(.73 if top else .19)*(1-u.ravel()**2)**.72,7)
        lashes = []
        for a in np.linspace(-.79,.985,78 if top else 38):
            a += rng.uniform(-.014,.012)
            root = lens(a,opening(a,side,top),side)
            t = np.linspace(0,1,5)
            span = rng.uniform(2.3,4.55)*(1.15+.28*a)*(1 if top else .46)
            x = side*((a+.58)*1.24+rng.uniform(-.47,.41))*t
            y = sign*span*t*(.14+.44*t)+sign*rng.uniform(-.22,.44)*t
            z = .25+span*t*(1-.32*t)
            lashes.append(tube(root+np.stack([x,y,z],axis=1),rng.uniform(.067,.115)*(1.04-t),
                                4,normal=(1,0,0)))
        yield label+"Lashes","Brow",combine(lashes)
        if top:
            line = lid[-3].copy()
            line[:,2] += .13
            yield "LidFold","Lid",tube(line,.1+.23*(1-u.ravel()**2)**.75,6)
    corner = lens(-.958,eye_line(-.958,side),side)
    yield "Corner","Lid",oval(corner+[.27*side,.03,.38],[1.03,.61,.45],16,8)
    # Layer individual, brushed hairs over the brow plane. They emerge
    # steeply near the root, then turn outward toward the temples.
    strokes = []
    for t in np.linspace(.004,.951,249):
        u = np.linspace(0,1,7)
        start = rng.uniform(-1.,.98)
        s = t+rng.uniform(-.017,.016)+u*(.05+.14*ease(t,0,.46))*rng.uniform(.63,.98)
        x = side*(10+44*s)
        y = 1764.88+5.69*np.sin(np.maximum(0,s)**1.43*2.67)-2.14*s**4+side*.23
        amplitude = 3.9*ease(s,-.11,.16)*ease(s,1.19,.53)
        y += amplitude*((1-.77*u)*start+(1.54-1.7*t)*u-.42*u*u)
        y += rng.uniform(-.33,.33)+rng.uniform(-.51,.39)*u
        z = skin_z(x,y)+.12+np.sin(.87*np.pi*u)*rng.uniform(.62,1.25)
        radius = rng.uniform(.087,.153)*(1.058-u**1.43)
        strokes.append(tube(np.stack([x,y,z],axis=-1),radius,5))
    yield "BrowHairs","Brow",combine(strokes)


def ear():
    yield "Pinna","Skin",oval([70.4,1730,-2.4],[11.2,28.8,13],36,23)
    yield "Concha","Lid",oval([79.6,1731,-.4],[1.7,15.8,8.63],24,13)
    helix = curve([[73,1745,7],[77,1756,4],[81.5,1758,-5],[84,1748,-12],
                   [82,1734,-14],[80,1721,-10],[77,1710,-5],[74,1706,.3]],39)
    yield "Helix","Skin",tube(helix,2.65,12,normal=(1,0,0),cap=True)
    inner = curve([[78,1745,4],[82,1745,-4],[82.5,1734,-6],[81,1723,-4],[78,1719,3]],24)
    yield "Antihelix","Skin",tube(inner,1.95,10,normal=(1,0,0),cap=True)
    yield "Tragus","Skin",oval([79.7,1727,6.8],[3.2,5.1,4.3],18,10)


def portrait():
    yield Part("Neck","Figure","Skin",neck(),"neck")
    yield Part("Face","Portrait","Complexion",head(),"head")
    for name,material,geometry in mouth():
        yield Part(name,"Portrait",material,geometry,"head")
    for side,prefix in ((1,"L_"),(-1,"R_")):
        for name,material,geometry in eye(side):
            yield Part(prefix+name,"Portrait",material,geometry,"head")
        for name,material,geometry in ear():
            yield Part(prefix+name,"Portrait",material,geometry if side>0 else mirror(geometry),"head")
