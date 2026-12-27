"""Geometric drape. All main crests move vertices, including the pushed cuffs."""
import numpy as np


def ease(x,lo,hi):
    v = np.clip((x-lo)/(hi-lo),0,1)
    return v*v*(3-2*v)


def bell(u):
    return np.exp(-u*u)


def pleat(height,width):
    t = height/width
    return bell(t)-.38*bell((t+1.22)*1.22)-.13*bell((t-1.46)*1.14)


def body_folds(x,y,z):
    u = np.sqrt(x*x+16)
    front = ease(z,-27,41)
    # Collar roll, collar attachment and a little slack at the clavicle.
    a = np.arctan2(x,z+5)
    neck = .84*pleat(y-(1616-3*np.cos(a)+1.6*np.sin(2*a)),4.8)*(.78+.26*np.sin(2*a))
    neck += .51*pleat(y-(1600-2*np.cos(2*a)-np.sin(3*a)),5)*(.66+.42*np.cos(a+.7))
    neck -= .95*bell((y-(1587-5.5*np.cos(a)))/2.5)
    neck += .7*pleat(y-1571+.001*x*x,6)*bell((x-8)/71)
    neck += .95*pleat(y-1555+.002*(x+13)**2,8)*bell((x-24)/56)
    # Quiet chest panel. The two halves pull in slightly different directions.
    chest = .94*pleat(y-(1480-.001*(x+44)**2+.45*np.cos(.094*x)),4.2)*bell((x+36)/37)
    chest += .66*pleat(y-1490+.03*x,4.4)*bell((x+34)/33)
    chest += 2.37*pleat(y-1363-.205*(x+121)+.00046*(x+63)**2+1.13*np.cos(.041*x),6.8)*bell((x+71)/84)
    chest += 1.3*pleat(y-1388-.22*(x+44),4.6)*bell((x+47)/48)
    chest += 1.8*pleat(y-1364+.038*(x-39)+.00065*(x-66)**2,5.4)*bell((x-77)/63)
    chest += 1.2*pleat(y-1355-.114*(x+81),4.2)*bell((x+135)/47)
    # Each oblique fold has its own terminal, axis, width and amplitude.
    belly = 1.65*pleat(y-1310-.083*(x+36)+.0005*(x+15)**2,7)*bell((x+68)/85)
    belly += 1.73*pleat(y-1296-.042*(x-40)-.00054*(x-98)**2,5.6)*bell((x-87)/76)
    belly += 1.42*pleat(y-1269+.105*(x-44)+.00062*(x-73)**2,5.7)*bell((x-99)/74)
    belly += 2.7*pleat(y-1244-.26*(x+124)+.00044*(x+107)**2,8.4)*bell((x+122)/60)
    belly += 2.85*pleat(y-1238+.068*(x+50)-.00072*(x+72)**2,8.2)*bell((x+50)/119)
    belly += 1.8*pleat(y-1214-.0009*(x-39)**2-.052*(x-46),8)*bell((x-79)/85)
    belly += 1.45*pleat(y-1214+.455*(x+109)-.0019*(x+111)**2,5)*bell((x+113)/54)
    belly += 2.18*pleat(y-1190+.45*(x+98)-.00175*(x+80)**2,7.1)*bell((x+87)/69)
    belly += 2.3*pleat(y-1171-.34*(x-65)-.00071*(x-85)**2,8.3)*bell((x-69)/69)
    belly += .96*pleat(y-1150-.22*(x-44),5.7)*bell((x-85)/59)
    belly += 1.67*pleat(y-1110+.30*(x+86)-.0018*(x+90)**2,6.2)*bell((x+109)/66)
    belly += 2.05*pleat(y-1108-.215*(x-84)-.0011*(x-96)**2,6.5)*bell((x-97)/65)
    # A shallow back yoke, scapular fans and slack converging on the belt.
    back = 1.14*pleat(y-1485-.0020*x*x,8.5)*bell(x/106)
    back += 1.83*pleat(y-1350-.44*(u-105),7.1)*bell((u-135)/61)
    back += 1.3*pleat(y-1388-.72*(u-116),5.2)*bell((u-146)/45)
    back += 1.74*pleat(y-1275-.16*(x-20)+.0018*x*x,9.3)*bell((x-51)/100)
    back += 2.1*pleat(y-1233+.19*(x+27)-.00051*x*x,10.7)*bell((x+68)/96)
    back += 2.4*pleat(y-1188-.0017*(x-12)**2,9.4)*bell((x+38)/116)
    back += 2.1*pleat(y-1143-.29*(u-82)+.0012*(x+17)**2,7.5)*bell((u-93)/57)
    back += 1.35*pleat(y-1115-.26*(u-97),6.2)*bell((u-127)/55)
    # Secondary creases terminate before the long folds that carry them.
    chest += .88*pleat(y-1379-.15*(x+71),3.75)*bell((x+87)/52)
    chest += .9*pleat(y-1367+.058*(x-7),4.0)*bell((x-41)/48)
    belly += 1.25*pleat(y-1316+.048*(x-42)+.0009*(x-72)**2,5.0)*bell((x-79)/74)
    belly += 1.61*pleat(y-1242+.114*(x-22)-.001*(x-15)**2,4.7)*bell((x-73)/93)
    belly += 1.12*pleat(y-1181-.41*(x-67),4.8)*bell((x-80)/48)
    belly += 1.77*pleat(y-1133+.42*(x+70)-.002*(x+54)**2,6.2)*bell((x+85)/45)
    belly += .88*pleat(y-1109+.028*(x+21)+.0013*(x+62)**2,5)*bell((x+26)/53)
    return 1.29*neck + ease(y,1080,1101)*((1.32*chest+1.29*belly)*front+back*(1-front))


def sleeve_folds(p,axis,hemline):
    x,y,z = p.T
    side = np.sign(x)
    cx,rx,rz,cz = axis(y,side)
    phi = np.arctan2((np.abs(x)-cx)/rx,(z-cz)/rz)
    h = y-hemline(p)
    # Cuff edge and three stacked, staggered folds. The outer elbow opens
    # out into broad, quieter folds while the inner forearm gathers.
    elbow = .5+.5*np.cos(phi)
    outward = .5+.5*np.sin(phi)
    k = 1.1+.17*np.sin(phi+.8*side)
    cuff = .6*bell((h-2)/2.7)-.9*bell((h-12.5)/2.1)
    cuff += 1.65*ease(h,10,19)*ease(h,90,47)
    cuff += (4.8+.58*side)*k*pleat(h-20-3.4*np.sin(phi+.4*side)-1.65*np.cos(3*phi),4.9)
    cuff += (5.4+.96*np.sin(2*phi))*pleat(h-34-5*np.sin(phi+.8*side)+2.35*np.sin(3*phi),5.4)
    cuff += (5.3-.75*side)*pleat(h-49-4*np.cos(2*phi-.3)-3*side*np.cos(phi),6.1)
    cuff += 4.3*(1-outward*.43)*pleat(h-61+8*np.sin(phi)-5*side*np.cos(phi),6.2)
    cuff += 3.1*elbow*pleat(h-76-20*np.sin(phi+.36)+5*side,5.6)
    cuff += 4.35*elbow*pleat(h-89-26*np.sin(phi+.48)+3*side,7.2)
    cuff += 1.52*(1-elbow)*pleat(h-79+10*np.sin(phi-.24)+5*side,10)
    cuff += 1.0*(1-outward)*pleat(h-112-21*np.sin(phi+.1)-8*side,9.2)
    # Keep a slight radial clearance in the valleys between stacked folds.
    return cuff + .7*ease(h,12,21)*ease(h,93,61)


def shoulder_folds(x,y,z):
    u = np.abs(x)
    side = np.sign(x)
    front = ease(z,-37,31)
    ax = u-162
    seam = 166 + .32*(y-1380) + .00072*(y-1455)**2 + (1-front)*6
    across = u-seam
    cap = (-1.22*bell(across/2.5)+.75*bell((across-4)/4.4)+.55*bell((across+6)/5.5))
    cap *= ease(y,1360,1408)*ease(y,1536,1517)
    pull = 1.52*pleat(ax-.09*(y-1386)-4,5)*bell((y-1441)/57)
    pull += 1.37*pleat(ax+.16*(y-1411)+side*1.7,5.8)*bell((y-1449)/59)
    pull += .92*pleat(ax+.36*(y-1382)-1.3*side,6.9)*bell((y-1420)/45)
    rays = 1.88*pleat(y-1383-.46*ax-.0026*ax**2+3*side,6)*bell((ax-32)/34)
    rays += 2.2*pleat(y-1377-.182*ax-.001*ax**2+4.1*side,4.5)*bell((ax-35)/43)
    rays += 1.44*pleat(y-1366+.049*ax+.00076*ax**2+5*side,5.2)*bell((ax-28)/36)
    rays += 1.31*pleat(y-1360+.23*ax+4*side,6.3)*bell((ax-24)/32)
    rays += 1.24*pleat(y-1392+.74*ax-3*side,5.7)*bell((ax+9)/21)
    rays += .87*pleat(y-1378-.092*ax+4*side,3.4)*bell((ax-26)/26)
    rays += 1.41*pleat(y-1375-.87*ax+5*side,4.6)*bell((ax-19)/29)
    mask = ease(np.abs(z+10),13,55)
    return mask*(1.30*cap + 1.22*pull*(.61+.39*front) + 1.39*rays*(.78+.22*front))


def sculpt(p,n,axis,hemline,scale=1):
    x,y,z = p.T
    u = np.abs(x)
    arm = ease(u,153,177)
    sleeve = sleeve_folds(p,axis,hemline)
    bias = (1.45*np.sin(.041*x+.008*y)+.67*np.cos(.076*x+.019*y)+.35*np.sin(.111*x-.035*y))
    body = body_folds(x,y+bias*ease(y,1575,1440),z)
    height = body*(1-arm)+sleeve*arm + shoulder_folds(x,y,z)
    return p + n*(scale*height[:,None]),height
