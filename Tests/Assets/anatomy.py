"""Anatomical volumes and joint weights for the drop-shoulder pose."""
import numpy as np
from studio import ease, Part
from hands import frame,location,DIGITS,fingertips
from knit import axis
from surface_net import pairs,adjacency,dot
from fitting import nearest


def rims(t):
    ab = np.stack([t.ravel(),t[:,[1,2,0]].ravel()],axis=1)
    _,ids,count = np.unique(np.sort(ab,axis=1),axis=0,return_index=True,return_counts=True)
    return ab[ids[count==1]]


def extend(p,t):
    """Finish the four open rims beyond the garment for free sliding."""
    p = p.copy()
    narrow = .147*ease(p[:,1],1597,1618)
    p[:,0] *= 1-narrow
    p[:,2] = (p[:,2]+4)*(1-narrow)-4
    points,tris = [p],[t]
    offset = len(p)
    all_edges = rims(t)
    x,y,z = p[all_edges[:,0]].T
    for side,mask,rows in ((1,x>165,13),(-1,x<-165,13),
                           (0,y<1070,8),(0,y>1600,4)):
        edges = all_edges[mask]
        start,ids = np.unique(edges,return_inverse=True)
        i,j = ids.reshape(-1,2).T
        a,b = edges.T
        x0,y0,z0 = p[start].T
        for step in range(1,rows+1):
            f = step/rows
            mix = ease(f,0,1)
            if side:
                cx,w,d,c = axis(y0,side)
                angle = np.arctan2((side*x0-cx)/(w-8),(z0-c)/(d-8))
                yy = y0+(1024-y0)*f
                _,_,r,s,_,_ = frame(yy,side)
                new = location(yy,(r-.65)*np.sin(angle),(s-.64)*np.cos(angle),side)
                new[:,0] *= side
                alpha = ease(f,-.08,.56)
                new[:,0] = x0+(new[:,0]-x0)*alpha
                new[:,2] = z0+(new[:,2]-z0)*alpha
            elif y0.mean()<1070:
                new = np.stack([x0*(1-.03*f),y0-53*f,z0*(1-.033*f)],axis=1)
            else:
                new = np.stack([x0*(1-.04*mix),y0+21*f,(z0+5)*(1-.04*mix)-5-f],axis=1)
            c,d = i+offset,j+offset
            tris.append(np.column_stack([b,a,c,c,d,b]).reshape(-1,3))
            points.append(new)
            offset += len(start)
            a,b = c,d
    result = np.row_stack(points),np.row_stack(tris)
    pairs(result[1])
    return result


def joints():
    # Positions in world space. Small clavicle and scapula contributions
    # spread the motion around the shoulder instead of pinching the cap.
    yield "Pelvis",None,(0,1000,-5)
    yield "Spine","Pelvis",(0,1140,-7)
    yield "Thorax","Spine",(0,1350,-9)
    yield "NeckBase","Thorax",(0,1549,-10)
    yield "Skull","NeckBase",(0,1671,-10)
    for s,prefix in ((1,"L_"),(-1,"R_")):
        def bone(name,parent,position):
            return prefix+name,prefix+parent if parent not in ("Pelvis","Thorax") else parent,position
        yield bone("Clavicle","Thorax",(s*39,1503,-15))
        yield bone("Shoulder","Clavicle",(s*193,1464,-12))
        yield bone("UpperTwist","Shoulder",(s*216,1352,-15))
        yield bone("Elbow","UpperTwist",(s*(227+s*2.7),1205,-22+s*7.6))
        yield bone("Forearm","Elbow",(s*237,1048,7+s*11))
        yield bone("Wrist","Forearm",(s*(244+s*3.6),897,38+s*15.5))
        for index,(digit,rows) in enumerate(zip(("Index","Middle","Ring","Little","Thumb"),DIGITS)):
            for k,j in enumerate([5,4,2]):
                y = rows[j][0]
                u,v,_ = fingertips(y,index,s)
                xyz = location(np.array([y]),u,v,s)[0]
                parent = digit+str(k) if k else "Wrist"
                yield bone(digit+str(k+1),parent,(s*xyz[0],xyz[1],xyz[2]))
        yield bone("Hip","Pelvis",(s*84,885,-6))
        yield bone("Knee","Hip",(s*100,521,8+s*8))
        yield bone("Ankle","Knee",(s*118,87,s*19))


def upper(x,y,z):
    lateral = np.abs(x)
    chest = ease(y,1138,1340)
    lower = ease(y,1075,1212)
    neck = ease(y,1517,1626)*ease(lateral,120,44)
    width = ease(y,1356,1470)
    arm = ease(lateral,163-33*width,178+70*width)
    arm *= ease(y,1545,1501)
    clav = ease(y,1350,1524)*ease(lateral,32,166)*(1-neck)
    arm *= 1-.18*clav
    clav *= 1-arm
    core = (1-arm-clav)*(1-neck)
    weights = {"Pelvis":core*(1-lower),"Spine":core*lower*(1-chest),
               "Thorax":core*lower*chest,"NeckBase":(1-arm-clav)*neck}
    for s,pr in ((1,"L_"),(-1,"R_")):
        strength = arm*(x*s>0)
        twist = ease(y,1441,1283)
        flex = ease(y,1304,1113)
        wrist = ease(y,1139,937)
        weights.update({pr+"Clavicle":clav*(x*s>0),pr+"Shoulder":strength*(1-twist),
                        pr+"UpperTwist":strength*twist*(1-flex),
                        pr+"Elbow":strength*twist*flex*(1-wrist),
                        pr+"Forearm":strength*twist*flex*wrist})
    return weights


def hand(x,y,z,side):
    pr = "L_" if side>0 else "R_"
    fore = ease(y,1139,937)
    wrist = ease(y,939,862)
    x = x*side
    cx,cz,_,_,a,b = frame(y,side)
    u,v = a*(x-cx)+b*(z-cz), -b*(x-cx)+a*(z-cz)
    weights = {pr+"Elbow":1-fore,pr+"Forearm":fore*(1-wrist)}
    centers = np.array([35,11,-12,-32])
    finger = np.argmin(np.abs(v[:,None]-centers),axis=1)
    # The curled index fingertip also crosses v=50. Separate the two
    # lobes along the slanted web, then fade into the ball of the thumb.
    tip = ease(v-.4*u,47,53)*ease(y,773,777)
    base = ease(v,26,46)*ease(u,3,-16)*ease(y,875,838)
    thumb = tip+(base-tip)*ease(y,820,847)
    palm = fore*wrist
    opening = ease(y,828,794)
    weights[pr+"Wrist"] = palm*(1-thumb)*(1-opening)
    for index,(name,rows) in enumerate(zip(("Index","Middle","Ring","Little","Thumb"),DIGITS)):
        digit = palm*(thumb if index==4 else (1-thumb)*opening*(finger==index))
        second = ease(y,rows[4][0]+9,rows[4][0]-9)
        last = ease(y,rows[2][0]+6,rows[2][0]-6)
        weights[pr+name+"1"] = digit*(1-second)
        weights[pr+name+"2"] = digit*second*(1-last)
        weights[pr+name+"3"] = digit*second*last
    return weights


def transfer(p,surface,names,w,complete=False):
    """Transfer garment weights or blend the forearm overlap into the hand."""
    (vertices,faces),bones,weights = surface
    use = np.ones(len(p),bool) if complete else p[:,1]>1024
    blend = np.ones(len(p)) if complete else ease(p[use,1],1024,1070)
    q,index = nearest(p[use],vertices,faces,return_faces=True)
    ids = faces[index]
    a,b,c = vertices[ids.T]
    n = np.cross(b-a,c-a)
    alpha = dot(np.cross(b-q,c-q),n)/dot(n,n)
    beta = dot(np.cross(c-q,a-q),n)/dot(n,n)
    coords = np.column_stack((alpha,beta,1-alpha-beta)).clip(0,1)
    interp = np.einsum("ij,ijk->ik",coords,weights[ids])
    w[use] *= (1-blend)[:,None]
    for name,values in zip(bones,interp.T):
        if np.max(values)<1e-6:
            continue
        if name not in names:
            names.append(name)
            w = np.column_stack([w,np.zeros(len(w))])
        w[use,names.index(name)] += values*blend
    return names,w


def skin_weights(part,surface=None):
    x,y,z = part.geometry[0].T
    ones = np.ones(len(x))
    if part.skin=="upper":
        weights = upper(x,y,z)
    elif part.skin=="wardrobe":
        # Independent posing copy only. Simulated clothes never inherit
        # this deformation or any skeleton targets.
        names,w = transfer(part.geometry[0],surface,[],np.empty((len(x),0)),True)
        return names,w/w.sum(axis=1,keepdims=True)
    elif part.skin=="pelvis":
        weights = {"Pelvis":ones}
    elif part.skin in ("handL","handR"):
        weights = hand(x,y,z,1 if part.skin=="handL" else -1)
    elif part.skin=="legs":
        hip = ease(y,957,811)
        knee = ease(y,603,453)
        foot = ease(y,141,73) if part.group!="Shoes" else ones
        weights = {"Pelvis":1-hip}
        for side,prefix in ((1,"L_"),(-1,"R_")):
            leg = hip*ease(side*x,-21,21)
            weights[prefix+"Hip"] = leg*(1-knee)
            weights[prefix+"Knee"] = leg*knee*(1-foot)
            weights[prefix+"Ankle"] = leg*knee*foot
    elif part.skin=="neck":
        base = ease(y,1517,1626)
        head = ease(y,1620,1694)
        weights = {"Thorax":1-base,"NeckBase":base*(1-head),"Skull":base*head}
    elif part.skin=="head":
        weights = {"Skull":ones}
    else:
        return [],None
    names = [n for n,w in weights.items() if w.max()>1e-7]
    w = np.column_stack([weights[n] for n in names])
    if part.skin=="upper":
        # Spread the joint transition by geodesic distance. A purely axial
        # falloff can stretch one edge across the axilla by several times.
        smooth = adjacency(part.geometry[1],np.zeros(len(w),bool))
        mix = ease(y,1033,1112)*ease(y,1616,1558)
        mix *= np.maximum(ease(np.abs(x),162,182),ease(y,1087,1245))
        for _ in range(250):
            w += .78*mix[:,None]*(smooth@w-w)
        w[w<1e-7] = 0
    if part.skin in ("handL","handR") and part.name.endswith("_Forearm"):
        # Round the transition at the knuckles along the skin. Diffusion
        # cannot jump between adjacent but disconnected finger pads.
        smooth = adjacency(part.geometry[1],np.zeros(len(w),bool))
        mix = ease(y,791,799)*ease(y,879,854)
        for _ in range(18):
            w += .78*mix[:,None]*(smooth@w-w)
        w[w<1e-7] = 0
    if part.skin in ("handL","handR") and surface is not None and np.any(y>1024):
        names,w = transfer(part.geometry[0],surface,names,w)
    if not np.allclose(w.sum(axis=1),1.,atol=1e-6) or w.min()<-1e-6:
        raise ValueError("Invalid skin weights on "+part.name)
    return names,w/w.sum(axis=1,keepdims=True)
