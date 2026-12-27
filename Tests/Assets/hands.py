"""Forearm, palm and all five fingers form one surface per side."""
import numpy as np

from surface_net import net, smooth, normals
from studio import Part, profile, bell, ease, mirror, rings, combine


# Height, centre X and Z, transverse and sagittal radii.
FOREARM = profile([
    [705,247,48,17.5,34], [800,247,48,18,39], [818,248,47,21,43],
    [850,248,45,22.5,42], [879,246,42,22.4,36], [897,244,38,22.8,32],
    [914,243,35,24.2,32], [942,242,30,26.5,33.5], [987,240,21,32,36],
    [1035,238,10,38.7,41], [1082,235,-5,42,45], [1120,232,-12,42,45],
    [1160,231,-17,38,41]])
# Fingertip centre toward the knuckle. Local transverse and lateral coordinates.
DIGITS = [
    [[729,-23,36,7.4],[738,-15,37,8.2],[749,-8,36,8.8],[764,-2,35,9.1],
     [783,1,34,9.9],[804,2,32,10.1],[831,1,30,11.4]],
    [[719,-34,10.5,7.8],[730,-23,11,8.5],[741,-13,11.4,9.2],[756,-6,11.5,9.6],
     [776,.2,10.7,10.2],[802,2,10.5,10.5],[832,2,10,12]],
    [[727,-38,-11.9,7.4],[736,-27,-12,8.0],[748,-15,-11,9.1],[766,-7,-11.2,9.3],
     [783,-1,-11.5,9.8],[804,1,-11,10],[837,1,-11,11.3]],
    [[743,-37,-32.5,6.5],[751,-27,-33,7.2],[762,-17,-33.2,7.8],[777,-9,-32.8,8.1],
     [791,-4,-32.6,8.8],[809,.4,-32,8.7],[836,0,-30,10]],
    [[787,-33,58,9],[800,-30,60.5,9.9],[816,-25,58,10.3],[836,-19,49,12],
     [850,-15,38,15],[866,-10,27,13.5],[880,-6,21,12.5]]]


def merge(a,b,r):
    return np.minimum(a,b)-.25/r*np.maximum(r-np.abs(a-b),0)**2


def frame(y,side):
    cx,cz,r,s = np.moveaxis(FOREARM(np.clip(y,705,1160)),-1,0)
    cx = cx+side*(2.5+1.1*ease(y,1085,964))
    cz = cz+side*(8.5+7*ease(y,1094,938))
    # Finger fan turned slightly toward the viewer.
    yaw = (.97 if side>0 else .16)*ease(y,1070,824)
    return cx,cz,r,s,np.cos(yaw),np.sin(yaw)


def location(y,u,v,side):
    cx,cz,_,_,a,b = frame(y,side)
    return np.stack([cx+a*u-b*v,y+u*0,cz+b*u+a*v],axis=-1)


def fingertips(y,index,side):
    rows = DIGITS[index]
    lo,hi = rows[0][0],rows[-1][0]
    u,v,r = np.moveaxis(profile(rows)(np.clip(y,lo,hi)),-1,0)
    flex = ease(y,810,lo)
    curl = (1.5,-2.,-3.5,-3.3,2.) if side>0 else (1.,-.6,-3.,-6.,-.5)
    u = u+flex*curl[index]
    v = v+flex*(6.,1.,-2.,-7.,0.)[index]
    return u,v,r


def field_for(side):
    def field(x,y,z):
        cx,cz,r,s,a,b = frame(y,side)
        u = a*(x-cx)+b*(z-cz)
        v = -b*(x-cx)+a*(z-cz)
        phi = np.arctan2(u,v)
        wrist = bell((y-911)/20)
        # Radius and ulna, thenar eminence, tendons and extensor ridge.
        r = r+1.15*bell((v+22)/10)*wrist
        r = r+1.7*bell((phi-.85)/.44)*bell((y-1046)/64)
        r = r+.85*bell((phi-.61-.004*(y-1007))/.11)*bell((y-1007)/94)
        r = r+.65*bell((phi-1.34-.006*(y-990))/.047)*bell((y-983)/71)
        r = r+.84*bell((phi-.39-.005*(y-999)-.053*np.sin(.074*y))/.075)*bell((y-1002)/82)
        r = r+.58*bell((phi-.49+.004*(y-1024))/.065)*bell((y-1050)/37)
        for center in (-30,-10,11,31):
            r = r+.91*bell((v-center*.87)/7.7)*bell((y-817)/17)*ease(u,0,10)
            r = r+.47*bell((v-center*(1-.006*(y-820)))/3.6)*bell((y-851)/41)*ease(u,0,12)
        r = r+3.3*bell((v-18)/17)*bell((y-847)/29)*ease(u,0,-9)
        power = 2.0+1.29*bell((y-821)/48)
        bottom = np.maximum(0,819-y)/22
        base = ((np.abs(u/r)**power+np.abs(v/s)**power+bottom**power)**(1/power)-1)*r
        for index,rows in enumerate(DIGITS):
            lo,hi = rows[0][0],rows[-1][0]
            du,dv,radius = fingertips(y,index,side)
            if index < 4:
                # Convex pads and the two interphalangeal joints.
                radius = radius+.6*bell((y-rows[2][0])/4.4)+.52*bell((y-rows[4][0])/5.4)
            dist = np.sqrt(((u-du)/1.025)**2 + ((v-dv)/.94)**2 +
                           (np.maximum(0,lo-y)+np.maximum(0,y-hi))**2)-radius
            blend = 8.8 if index==4 else 1.2+7.1*ease(y,790,816)
            base = merge(base,dist,blend)
        return base
    return field


def nails(side):
    for i,rows in enumerate(DIGITS):
        y0 = rows[0][0]
        h = np.linspace(-1,1,12)[:,None]
        y = y0+5.0+6.7*h
        u,v,r = fingertips(y,i,side)
        theta = (1.36 if i==4 else .04)+np.linspace(-.72,.72,9)[None,:]*(1-.25*h**4)
        r = (r+.27-.08*h*h)*np.sqrt(1-(np.maximum(0,y0-y)/r)**2)
        q = location(y,u+1.025*r*np.cos(theta),v+.94*r*np.sin(theta),side)
        yield rings(q,closed=False,reverse=True)


def vessels(phi,y,side):
    """Narrow ridges with a short branch inside the forearm."""
    a = (y-985.)*.012
    x = phi+.27-.39*a-.051*np.sin(.09*y+side)-.019*np.sin(.16*y)
    b = phi-.43+.36*a-.093*np.cos(.041*y)
    first = bell(x/.086)*bell((y-1009.)/81.)
    second = bell(b/.069)*bell((y-1032.)/63.)
    branch = bell((x+.019*(y-998))/.061)*bell((y-1019)/25)
    return first+.78*second+.65*branch


def landmarks(p,t,side):
    x,y,z = p.T
    cx,cz,r,s,a,b = frame(y,side)
    u = a*(x-cx)+b*(z-cz)
    v = -b*(x-cx)+a*(z-cz)
    phi = np.arctan2((x-cx)/r,(z-cz)/s)
    alpha = phi+.0056*(y-1025)
    # Brachioradialis and the valley between the two muscle groups.
    shift = 2.13*bell((alpha+.55)/.43)*bell((y-1030)/55)
    shift += 1.24*bell((phi-.58)/.60)*bell((y-1023)/66)
    shift -= 1.53*bell((alpha-.085)/.205)*bell((y-1029)/60)
    shift -= 1.17*bell((phi+.81+.0024*(y-956))/.25)*bell((y-966)/66)
    shift += .82*vessels(phi,y,side)
    # Distal radius and two tendons at the wrist.
    shift += 1.86*bell((phi+.95)/.35)*bell((y-916)/12.)
    shift += .87*bell((phi-.34+.0023*(y-910))/.12)*bell((y-934)/48.)
    shift += .74*bell((phi-.68-.0021*(y-910))/.126)*bell((y-920)/41.)
    shift *= ease(y,902,936)*ease(y,1090,1056)
    # Knuckles and extensor tendons converge toward the wrist.
    ext = np.zeros_like(y)
    for c in (-30,-10,11,31):
        track = v-c*(1-.0083*(y-816))
        ext += 1.83*bell((v-c)/6.7)*bell((y-813.)/10.)
        ext += .76*bell(track/2.95)*bell((y-848)/29.)
        ext -= .91*bell((v-c-8.)/5.6)*bell((y-826)/19.)
    shift += ext*ease(u,0,13)
    shift -= .59*bell((y-887-.12*v)/1.24)*ease(u,-7,-17)
    shift -= .43*bell((y-894-.06*v)/1.6)*ease(u,-7,-17)
    return p+normals(p,t)*shift[:,None]


def forearm(side,pitch=None):
    pitch = pitch or (1.55 if side==1 else 1.56)
    field = field_for(side)
    p,t,r = net(field,693.,1151.,pitch,bounds=((164.,301.),(-83.,157.)))
    p = smooth(p,t,r,field,5)
    p = landmarks(p,t,side)
    name = "L" if side==1 else "R"
    for label,mesh,material in [("Forearm",(p,t),"Arm"),("Nails",combine(nails(side)),"Nails")]:
        yield Part(name+"_"+label,"Figure",material,
                   mesh if side==1 else mirror(mesh),"hand"+name)
