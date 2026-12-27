"""Double pleated wool trousers and the underlying lower-body volumes."""
import numpy as np
from surface_net import net,smooth,normals,pairs
from scipy.spatial import cKDTree
from studio import Part,combine,profile,bell,ease,tube,curve,loft,mirror,oval
from drapery import pleat
from knit import torso

# Height / centre X and Z / half width / depth.
LEG = profile([
    [60,118,7,66,76],[103,118,5,68,78],[138,117,7,66,77],
    [238,113,6,65,76],[365,107,2,66,80],[467,102,6,68,80],
    [540,98,11,70,83],[658,94,6,77,91],[764,92,.5,84,101],
    [805,91,-2,87,107],[883,89,-3,90,110],[945,88,-4,86,108],
    [1010,83,-5,77,96],[1098,77,-5,73,95]])
HIP = profile([
    [752,175,112,-7],[803,175,116,-7],[842,178,121,-7],
    [904,180,127,-7],[953,175,123,-8],[1006,163,118,-7],
    [1038,155,112,-5],[1080,151,110,-4],[1098,150,110,-4]])


def union(a,b,r):
    return np.minimum(a,b)-.25/r*np.maximum(0,r-np.abs(a-b))**2


def trouser_field(x,y,z):
    u = np.abs(x)
    cx,cz,w,d = np.moveaxis(LEG(y),-1,0)
    step = np.sign(x)*ease(y,906,217)
    dz = z-cz-19*step
    leg = (np.sqrt(((u-cx)/w)**2+(dz/d)**2)-1)*w
    ph = np.maximum(756,y)
    w,d,cz = np.moveaxis(HIP(ph),-1,0)
    wa,da,ca = np.moveaxis(torso(np.maximum(1030,y)),-1,0)
    alpha = ease(y,999,1046)
    w,d,cz = w+(wa+1.73-w)*alpha,d+(da+1.73-d)*alpha,cz+(ca-cz)*alpha
    power = 2.24-.18*ease(y,956,1064)
    hip = ((u/w)**power+np.abs((z-cz)/d)**power)**(1/power)
    hip = (hip-1)*w
    underside = 801-y+.005*(z+13)**2-.004*u*u
    seat = -union(-hip,-underside,37)
    garment = union(leg,seat,23.)
    blend = ease(y,872,983)
    return garment+(seat-garment)*blend


def shape(p):
    x,y,z = p.T
    u = np.abs(x)
    side = np.sign(x)
    cx,cz,w,d = LEG(y).T
    s = ease(y,906,217)*side
    v = z-cz-19*s
    front = ease(v,34,75)
    back = ease(v,-36,-84)
    left = (u-cx)/w
    # Waist darts and center fly, softly recessed side pockets.
    dart = u-86-.082*(y-947)
    fly = x+9+4*ease(y,948,872)
    hip = 2.65*pleat(dart,8.8)*bell((y-942)/108)
    hip += 1.6*pleat(dart-27+.16*(y-945),8.2)*bell((y-982)/87)
    hip -= 1.76*bell(fly/3.7)*ease(y,846,896)*ease(y,1052,1033)
    hip += 1.65*bell((x-8)/19)*bell((y-964)/95)
    hip += 2.*pleat(y-850-.47*u+5*side,10)*bell((u-65)/56)
    hip -= 1.5*pleat(y-819-.21*u-7*side,13)*bell((u-51)/62)
    pocket = (u-134+.24*(y-992))
    hip += 2.44*pleat(pocket,7)*bell((y-983)/54)
    # Tension across the seat, a long broken crease down each leg.
    seat = -3.2*bell(x/7.)*bell((y-886)/86)
    seat += 2.23*pleat(y-792+.2*(u-78)+4*side,10)*bell((u-82)/81)
    line = u-cx+4.4*np.sin(.009*y+.45*side)-4.75*s
    press = (2.3*pleat(line,7.)+1.2*bell(line/15.5))*(.72+.28*bell((y-710)/156))
    press *= ease(y,133,215)*ease(y,967,839)
    knee = 2.22*pleat(y-521+.28*(u-cx)+13*side,12)*bell((left+.73)/.51)
    knee += 1.61*pleat(y-472-.26*(u-cx)+15*side,11)*bell((left+.45)/.64)
    knee += 3.08*pleat(y-519-.39*(u-cx)+7*side,9)*back
    knee += 2.46*pleat(y-490+.23*(u-cx)+11*side,10)*back
    # Trouser break over the shoe with a partial back fold.
    a = np.arctan2(u-cx,v)
    hem = 1.1*bell((y-90)/4.)
    hem += (4.1*pleat(y-134+16*np.sin(a+.91*side)+8*side,13)+
            3.1*pleat(y-164+19*np.sin(a-.25*side)-4*side,11))*ease(v,-13,48)
    hem += 2.1*pleat(y-118+.38*v+6*side,8.5)*bell((left-.8)/.67)
    seam = -.76*bell((v+9)/4.6)*ease(left,.41,.9)*ease(y,969,846)
    return ((hip*front+seat*back+press*(front+.6*back)+knee+hem+seam)*ease(y,1040,1024))


def project_detail(line,p,t):
    """Project a seam in the sewing plane without moving its control line."""
    centers = p[t,:2].mean(axis=1)
    ids = cKDTree(centers).query(line[:,:2],k=48)[1]
    a,b,c = np.moveaxis(p[t[ids]],2,0)
    e,h,v = b-a,c-a,line[:,None]-a
    def det(x,y):
        return x[:,:,0]*y[:,:,1]-x[:,:,1]*y[:,:,0]
    area = det(e,h)
    u,w = det(v,h)/area,det(e,v)/area
    height = a[:,:,2]+u*e[:,:,2]+w*h[:,:,2]
    valid = (u>=-1e-6)&(w>=-1e-6)&(u+w<1.000001)
    direction = np.sign(line[:,2])
    highest = np.max(np.where(valid,height*direction[:,None],-np.inf),axis=1)
    if not np.all(np.isfinite(highest)):
        raise ValueError("Seam missed a panel")
    line[:,2] = (highest+.18)*direction
    return line


def trousers(pitch=4.):
    p,t,rim = net(trouser_field,79,1044,pitch,bounds=((-195,195),(-157,161)))
    p = smooth(p,t,rim,trouser_field,7)
    x,y,z = p.T
    p += normals(p,t)*shape(p)[:,None]
    y += (5*np.sin(.045*x+.63)+.14*(z-19*np.sign(x)))*ease(y,144,80)
    pairs(t)
    yield Part("PleatedTrousers","Tailoring","Wool",(p,t),"legs")
    for name,material,strokes in [
        ("FlySeam","Seams",[
            [[-9,1043,132],[-9,964,132],[-12,906,132],[-13,863,132],[-5,841,132],[8,830,132]],
            [[18,1043,132],[18,967,132],[20,901,132],[20,869,132],[16,845,132],[7,831,132]]]),
        ("SeatSeam","Seams",[[[0,1043,-146],[0,971,-146],[0,918,-146],[0,847,-146]]]),
        ("SlantedPockets","Seams",[[[s*121,1040,85],[s*134,999,88],
            [s*145,955,86],[s*160,910,69]] for s in (1,-1)]),
        ("WeltPockets","Thread",[[[s*23,974,-133],[s*70,974,-129],
            [s*109,978,-117],[s*124,980,-108]] for s in (1,-1)])]:
        geos = []
        for stroke in strokes:
            line = project_detail(curve(stroke,78),p,t)
            geos.append(tube(line,1.08 if "Pockets" in name else .60,7,normal=(0,0,1)))
        yield Part(name,"Tailoring",material,combine(geos),"legs")


def lower_body():
    # Independent volumes below the collision cut. Kept with the figure
    # for skinning and fitting, hidden by the finished trousers.
    pelvis = loft([[813,0,-5,53,49],[835,0,-7,106,87],[893,0,-7,155,108],
                   [955,0,-7,157,109],[1008,0,-6,149,106],[1066,0,-4,143,101]],34,64)
    yield Part("Hips","Underlay","Skin",pelvis,"legs")
    for side,prefix in ((1,"L_"),(-1,"R_")):
        leg = loft([[38,118,19*side,30,38],[94,118,19*side,31,37],
                    [161,117,4+18*side,32,40],[234,114,1+17*side,39,49],
                    [313,110,-4+14*side,48,62],[376,106,-6+12*side,51,65],
                    [454,102,3+9*side,47,52],[521,99,11+8*side,51,57],
                    [583,97,8+5*side,56,62],[679,94,2+3*side,62,76],
                    [766,91,-2,69,84],[838,85,-4,74,91],[893,82,-4,71,80],
                    [951,75,-7,58,60]],68,52)
        foot = oval([118,41,19*side+47],[46,40,113],48,24)
        for name,geo in (("Leg",leg),("Foot",foot)):
            yield Part(prefix+name,"Underlay","Skin",geo if side>0 else mirror(geo),"legs")
