"""Original loafers, soles, metalwork and the two fine wrist bands."""
import numpy as np
from studio import Part,combine,ease,curve,profile,oval,rings,tube
from hands import frame,location,fingertips


def last(a,v,height,width,depth,forward):
    # The plan of the last has a plantigrade heel and medial toe box.
    f = np.cos(a)
    side = np.sin(a)
    bulb = (1-.23*np.exp(-((f+.32)/.46)**2)+.07*np.exp(-((f-.44)/.24)**2))
    x = (width*side*(1+v*(bulb*(1+.28*f**2)-1)) - 4.6*f*v)
    z = forward+depth*f
    arch = 6*ease(v,.72,1)*np.exp(-((z-18)/42)**2)
    y = height+ease(z,133,208)**1.4*(6+2.7*v)+arch
    return np.stack((x,y,z),axis=-1)


def on_foot(p,side):
    a = .173 if side==1 else .214
    x,y,z = np.moveaxis(p,-1,0)
    return np.stack([side*(118+x*np.cos(a)+z*np.sin(a)),y,
                     side*19-x*np.sin(a)+z*np.cos(a)],axis=-1)


def shoes(side):
    prefix = "L_" if side>0 else "R_"
    def part(name,material,geo):
        p,t = geo
        return Part(prefix+name,"Shoes",material,(on_foot(p,side),
                    t if side>0 else t[:,::-1]),"legs")
    def shell(rows):
        a = np.arange(88)*(np.pi/44)
        return rings(np.stack([last(a,*v) for v in rows]),cap=True)
    yield part("Sole","Rubber",shell([
        [1,1,52.1,132,56],[1,2.9,54,134,56],[1,8,54.3,134.8,56],
        [1,11.9,54.7,135.2,56],[1,13,54,133,56]]))
    yield part("Welt","Leather",shell([
        [1,12.4,53,133,56],[1,13.6,55,135,56],[1,17.7,54.6,134.8,56],
        [1,20,53.2,133,56]]))
    yield part("Vamp","Footwear",shell([
        [1,17.7,51.9,131.8,56],[1,23.7,52.2,132,56],[1,34.5,52.1,131,56],
        [1,41.3,51.4,129.5,56],[.95,47,50.3,125.9,54.2],
        [.89,53.5,48.9,117.7,50],[.82,58.4,47.3,104,40.6],
        [.78,63.6,46.7,88,28],[.58,69.5,45.3,77,19.1],[.38,80,43.7,61,9.6],
        [.21,91,41.6,55,4],[.04,108,40.4,50,2],[0,157,41,46,0]]))
    a = np.linspace(-1.64,1.64,79)
    seam = last(a,.88,53.4,49.1,117.5,50.1)
    yield part("Apron","Thread",tube(seam,1.33,8,normal=(0,1,0)))
    a = np.linspace(0,2*np.pi,136)
    sole = last(a,1,18.85,54.2,134.5,56)
    yield part("Piping","Seams",tube(sole,.76,8,normal=(0,1,0)))
    # Strap follows the convex vamp and curves down around the instep.
    paths = []
    for h in np.linspace(-1,1,8):
        p = curve([[-48,36,75],[-43,52,83],[-31,63,89],[-15,70,92],
                   [0,72,93],[15,70,92],[31,63,89],[43,52,83],[48,36,75]],43)
        p[:,2] -= 11*h
        p[:,1] += 3.9*h+1.9*(1-h*h)
        paths.append(p)
    yield part("Saddle","Leather",rings(np.stack(paths),closed=False))
    trims = []
    for s in (-1,1):
        center = np.array([s*23,73,95])
        a = np.linspace(0,2*np.pi,27)
        ring = np.column_stack([7*np.cos(a),-1.6*np.sin(a),5.3*np.sin(a)])
        ring[:,1] -= s*.33*ring[:,0]
        trims.append(tube(center+ring,1.48,8,normal=(0,1,0)))
        trims.append(tube(curve([[s*21,73,95],[s*12,78,95],[s*3,79,95],[0,77,94]],20),1.81,8))
    yield part("Bit","Graphite",combine(trims))


def jewellery():
    side = 1
    bands,beads = [],[]
    for i,y0 in enumerate((909,920)):
        theta = np.linspace(0,2*np.pi,118)
        y = y0+2.6*np.sin(theta+.62*i)
        _,_,r,d,_,_ = frame(y,side)
        path = location(y,(r+3.68)*np.sin(theta),(d+3.4)*np.cos(theta),side)
        bands.append(tube(path,1.21 if i else 1.68,9,normal=(0,1,0)))
        if i:
            beads += [oval(v,[2,2.17,2],10,7) for v in path[:-1:3]]
    yield Part("WristChain","Accents","Graphite",combine(bands),"handL")
    yield Part("WristBeads","Accents","Buckle",combine(beads),"handL")
    a = np.arange(40)*np.pi/20
    rows = []
    for y0,extra in ((779,1.22),(779.36,1.76),(780,2.1),(785.9,2.1),(786.5,1.71),(786.9,1.22)):
        y = y0-.61*np.sin(a)
        u,v,r = fingertips(y,2,side)
        rows.append(location(y,u+(r+extra)*np.sin(a),v+(r+extra-.6)*np.cos(a),side))
    yield Part("Signet","Accents","Graphite",rings(np.stack(rows)),"handL")
