"""Cropped silver hair. The part, crown, temples and nape have separate flows."""
import numpy as np
from portrait import HEAD,front_shape
from studio import Part,combine,curve,rings,ease,unit,profile,tube

LINE = profile([[0,1813],[15,1818],[35,1818],[48,1806],[58,1803],
                [66,1788],[73,1756],[77,1761],[88,1767],[101,1760],
                [118,1727],[143,1705],[160,1697],[180,1694]])


def border(a):
    b = np.rad2deg(np.arccos(np.clip(np.cos(a),-1,1)))
    return LINE(b)[...,0]+1.6*np.sin(7*a+.8)+1.9*np.sin(4*a+.7)


def scalp(a,y,pad):
    a,y = np.broadcast_arrays(a,y)
    w,f,b = np.moveaxis(HEAD(y),-1,0)
    x = w*np.sin(a)
    z = front_shape(x,y,np.cos(a))
    height = ease(y,1772,1873)
    n = np.stack((1.2*x,(y-1777)*height,z+7),axis=-1)
    n /= np.linalg.norm(n,axis=-1,keepdims=True)
    return np.stack((x,y,z),axis=-1)+n*np.broadcast_to(pad,a.shape)[...,None]


def cap():
    a = np.arange(156)[None,:]*(np.pi/78)
    v = np.linspace(0,1,42)[:,None]
    y = border(a)+(1871.32-border(a))*np.sin(v*np.pi*.5)
    pad = -.34+ease(v,0,.20)*3.17+ease(v,.16,.84)*6
    return rings(scalp(a,y,pad),cap=False)


def lock(path,width,depth,tip=0,around=7,point=0):
    u = np.linspace(0,1,len(path))
    n = unit(np.gradient(path,axis=0))
    reference = (path-[0,1785,-7])*[1.,1.07,.80]
    # Transport a lateral axis without flipping at the crown.
    cross = unit(np.cross(n,reference))
    for i in range(1,len(path)):
        if np.dot(cross[i],cross[i-1])<0:
            cross[i] *= -1
    out = unit(np.cross(cross,n))
    a = np.arange(around)*(2*np.pi/around)
    shapes = (.30+.70*np.sin(np.pi*(.09+.91*u))**.60)*(1-u**(1.8+tip))**.66+.014
    shapes *= (.4+.60*ease(u,-.16,.32))
    center = path+cross*(((2.2+point)*np.sin(u*4.1))*u)[:,None]
    geo = center[:,None]+shapes[:,None,None]*(width*cross[:,None]*np.sin(a)[:,None]+
        depth*out[:,None]*np.cos(a)[:,None])
    return rings(geo),out,cross,shapes


def locks(random):
    # Under-cut between the ears and nape, soft feathering under the top.
    for level in range(3):
        for i in range(74):
            a = np.deg2rad(53+(254/74)*(i+random.random()))
            bend = np.sin(a)*random.uniform(.015,.14)
            v = np.linspace(0.,1.,11)
            az = a+(v-.65)*bend
            y = border(a)+5+level*13+random.uniform(-17,6)
            start = min(y+random.uniform(50,87),1867)
            lift = random.uniform(4.5,9.2)+level*.81
            pad = 1+lift*np.sin(v*2.46)**.70+level*.54
            q = scalp(az,start+(y-start)*v,pad)
            q[:,0] += random.uniform(-4.,4.)*v**2
            yield q,random.uniform(3.15,6.3),2.35,"SteelHair" if level==0 else "SilverHair"
    for i in range(96):
        a = np.pi*2*random.random()
        v = np.linspace(0.,1.,15)
        y = 1868+(border(a)+random.uniform(-27.,5.)-1868)*v**1.48
        bend = .19*np.sin(a)+random.uniform(-.13,.15)
        az = .27*(1-v)+a+v*bend
        pad = random.uniform(7.,12.)+10*np.sin(v*np.pi)**.84
        q = scalp(az,y,pad)
        q[:,0] += 7*(1-v)
        yield q,random.uniform(3.8,7.4),2.8,"SilverHair"
    # Strands on top radiate from a part off the centerline.
    for side in (1,-1):
        for level in range(3):
            for i in range(27):
                f = (i+random.random())/27
                a = side*(1.01+2.23*f)
                y = 1781+35*np.cos(.96*a)+random.uniform(-12.,12.)+level*7
                start = [random.uniform(4,22),1863-level*2,34-89*f]
                high = 1897-17*f+level*3+random.uniform(-7.,7.)
                path = np.array([start, [side*(23+10*f),high,52-110*f],
                        [side*(52+15*f-42*f**4),high-19+10*f,62-143*f],
                        scalp(a-.15*side,y+(1864-y)*.57,17+2*level),
                        scalp(a,y,12+level*2)])
                path[2] += random.uniform(-5.,5.,size=3)
                yield curve(path,19),random.uniform(6,10),random.uniform(2.2,4.6),"SilverHair"
    # Uneven, swept fringe. Shorter on the parted side and two stray wisps.
    for side,count in ((-1,38),(1,20)):
        for i in range(count):
            f = (i+random.random())/count
            dx = random.uniform(-6,6)
            rise = random.uniform(-7,9)
            x0 = 22-7*f+dx
            x = (18-94*f if side<0 else 30+46*f)+dx
            y = 1819-35*f-13*np.sin(3.4*f)+random.uniform(-15.,10.)
            if side<0:
                y -= 6+9*np.sin(6.3*f)
            a = np.arcsin(np.clip(x/77,-.98,.98))
            tip = scalp(a,y,8+random.uniform(0,7))
            tip[0] = x
            tip[2] += random.uniform(-2,3)
            direction = side*random.uniform(2,12)
            q = np.array([[x0,1850,10+rise],[x0+side*6,1892+rise,51-19*f],
                          [x0*.48+x*.52,1876+rise,88-19*f],
                          [.63*x+.37*x0,y+.46*(1864-y)+.45*rise,tip[2]+9+1.31*rise],
                          tip+[direction,0,-.8]])
            q[2,0] += side*5
            q[3,0] += side*random.uniform(-6,14)
            yield curve(q,25),random.uniform(4.2,8.67),random.uniform(2.12,4.01),"SilverHair"


def flyaways(path,width,depth,out,lateral,weight,rng,count):
    """Sweep fine, tapered strands over a shared guide with independent ends."""
    t = np.linspace(0.,1.,len(path))
    for i in range(count):
        d = rng.uniform(-.98,.98)
        shift = d+rng.uniform(-.52,.42)*np.sin(t*np.pi*1.9)
        wave = rng.uniform(.29,1.04)*np.sin(10*t+rng.uniform(-3,3))
        lift = rng.uniform(-.28,1.45) if i else rng.uniform(1.5,4.8)
        p = path+(width*shift*weight+wave)[:,None]*lateral
        p += out*(depth*weight*np.sqrt(1-d*d)+lift*np.sin(t*2.61))[:,None]
        tip = rng.normal([-.6,-3.,.6],[2.91,3.7,2.74])
        p += tip*t[:,None]**3
        if i==0:
            p += np.sin(np.pi*t)[:,None]*rng.normal(0.,2.,3)
        rad = rng.uniform(.061,.187)*(.12+.88*(1-t**2.7))
        fibre = tube(p,rad,4,normal=(.201,.64,.7))
        yield "SteelHair" if d<-.55 else ("PearlHair" if d>.06 else "SilverHair"),fibre


def sideburns(rng):
    for side in (-1,1):
        for i in range(126):
            a = rng.uniform(.982,1.38)
            h = border(a)+rng.uniform(-26,-4)
            f = np.linspace(0,1,11)
            v = side*(a+.104*(1-f)+rng.uniform(-.068,.08)*np.sin(2.5*f))
            y = 1812*(1-f)+h*f
            p = scalp(v,y,1.5+2.65*np.sin(3.21*f)+rng.uniform(0,2.54))
            p[:,2] += f**2*rng.uniform(-4.2,4.62)
            yield p,rng.uniform(.32,1.86),rng.uniform(.27,.84),("SteelHair" if i%4 else "SilverHair")


def parting(rng):
    # A second sweep joins the temple locks with the top of the scalp.
    for sign in (-1,1):
        for _ in range(66):
            t = np.linspace(0,1,17)
            a = rng.uniform(.43,1.23)
            end = rng.uniform(1786,1817)
            end -= 12*(a-.43)
            az = sign*(a+.13*np.sin(3.4*t)+rng.uniform(-.23,.32)*t)
            y = 1868-(1868-end)*t**1.28
            pad = 3.4+rng.uniform(7,12)*np.sin(t*np.pi*.73)**.84
            p = scalp(az,y,pad)
            p[:,0] += 7.5*(1-t)+rng.uniform(-4.3,4.5)
            yield p,rng.uniform(2,4.1),rng.uniform(.91,2.85),("SteelHair" if rng.random()>.65 else "SilverHair")


def hair():
    random = np.random.default_rng(870)
    micro = np.random.default_rng(17842)
    sets = {"SteelHair":[cap()],"SilverHair":[],"PearlHair":[]}
    def fringe():
        for i in range(38):
            v = random.uniform(-1.,1.)
            tip = [2+36*v,1779+random.uniform(-18,17)+7*np.sin(v*5),101+random.uniform(-7,6)-7*v*v]
            q = np.array([[21,1866,23],[17,1897+random.uniform(-9,7),55],
                      [15+6*v,1878+random.uniform(-10,4),95],
                      [20+23*v,1822+random.uniform(-11,9),113+random.uniform(-7,9)],tip])
            q[:,0] += random.normal(0.,5.,5)
            yield curve(q,23),random.uniform(1.68,5.06),random.uniform(1.17,2.63),"SilverHair"
    guides = list(locks(random))+list(fringe())+list(sideburns(random))
    for path,width,depth,color in guides+list(parting(np.random.default_rng(731))):
        mesh,out,lateral,weight = lock(path,width,depth,point=random.uniform(-4,4))
        shade = color if color=="SteelHair" or micro.random()>.12 else "SteelHair"
        sets[shade].append(mesh)
        for _ in range(2 if width>2.6 else 0):
            v = np.linspace(0,1,len(path))
            d = random.uniform(-.81,.85)
            offset = lateral*(width*d*weight[:,None])+out*(depth*np.sqrt(1-d*d)*weight[:,None])
            tip = random.uniform(-2,3,size=3)
            q = path+offset+v[:,None]**2*tip
            fine = lock(q,random.uniform(.31,.79),.34,around=4,point=random.uniform(-4,1))[0]
            sets["PearlHair" if random.random()>.31 else "SteelHair"].append(fine)
        count = 9 if len(path)>=20 else (4 if len(path)>=13 else 1)
        for name,fibre in flyaways(path,width,depth,out,lateral,weight,micro,count):
            sets[name].append(fibre)
    for material,parts in sets.items():
        p,t = combine(parts)
        x,y,z = p.T
        # Round the raised ribbons over the centre part into one cranial arc.
        high = 1898.6-.0058*(x-4)**2-.0014*(z-14)**2
        high += 2.61*np.sin(.128*x+.087*z)
        excess = np.logaddexp(0,(y-high)/3.6)*3.6
        p[:,1] -= .93*excess*ease(y,1847,1886)
        p[:,0] -= 4.9*ease(y,1818,1887)
        # Keep the roots swept forward but clear both irises.
        p[:,1] += 13.1*ease(z,67,92)*ease(y,1802,1759)*ease(np.abs(x),61,42)
        yield Part(material+"Layers","Hair",material,(p,t),"head")
