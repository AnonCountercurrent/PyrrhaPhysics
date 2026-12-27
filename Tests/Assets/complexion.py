"""Original, deterministic surface colours for the portrait, in linear RGB."""
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

from portrait import HEAD, mouth_line, opening
from hands import frame, vessels
from studio import bell, ease

SKIN = (.53,.285,.179)


def mapped_coordinates(part):
    """The local charts are attached in the bind pose, before any skinning."""
    x,y,z = part.geometry[0].T
    if part.material=="Complexion":
        w,front,back = HEAD(y).T
        angle = np.arcsin(np.clip(x/w,-1,1))
        # The hidden back of the head uses unpainted skin.
        u = np.where(z>(front+back)*.5,.5+angle/3.46,.003)
        return np.stack((u,(y-1637.)/239.),axis=-1)
    if part.material=="Iris":
        side = np.sign(x)
        return np.stack((.5+(x-side*31.28+.18)/13.0,.5+(y-1755.15-.28*side)/13.0),axis=-1)
    if part.material=="Arm":
        cx,cz,r,s,_,_ = frame(y,1 if x.mean()>0 else -1)
        phi = np.arctan2((np.abs(x)-cx)/r,(z-cz)/s)
        chart = np.arcsin(np.clip(np.sin(phi),-1.,1.))
        chart = chart*ease(y,841,919)+(np.abs(x)-cx)*.024*ease(y,919,841)
        return np.stack((.5+chart/3.46,(y-690.)/480.),axis=-1)
    return None


def save_rgb(path,rgb):
    Image.fromarray(np.rint(np.clip(rgb,0,1)*255).astype("u1")).save(path)


def iris(res):
    # Fibrils are continuous across the polar seam. A dark rim frames
    # the cooler radial fibres, and the inner ring is slightly warmer.
    r,c = np.mgrid[:res,:res]
    x,y = ((c+.5)/res-.5)*13,(.5-(r+.5)/res)*13
    d = np.sqrt(x*x+y*y)
    a = np.arctan2(y,x)
    t = a+.027*np.sin(16*a+2*d)+.008*np.sin(24*a-3.6*d)
    streak = .18*np.sin(59*t)+.14*np.cos(109*t+.83*d)+.12*np.cos(23*t+1.75*d)
    streak += .23*np.cos(38*t-3*d)*np.cos(55*t)+.13*np.sin(157*t+d)
    streak += .085*np.sin(210*t+.9*d)
    fibres = np.clip(.85+streak,.32,1.65)
    tint = np.stack([.036+.054*bell((d-3.24)/.48),.078+.034*bell((d-3.6)/.61),
                     .094+.02*bell((d-4.6)/.48)],axis=2)
    tint *= (fibres*(1-.38*ease(y,-.8,4.4)))[...,None]
    rim = ease(d,5.9,5.12)*ease(d,2.24,2.67)
    return tint*rim[...,None]+np.array([.006,.009,.012])*(1-rim[...,None])


def complexion(res):
    # A 239 mm portrait chart shared by the face, lips and eyelids.
    rng = np.random.default_rng(50498)
    a = 3.46*((np.arange(res)[None,:]+.5)/res-.5)
    y = 1876.-239.*(np.arange(res)[:,None]+.5)/res
    x = np.sin(a)*HEAD(y)[...,0]
    u = np.abs(x)
    f = ease(np.abs(a),1.50,.96)
    grain = rng.standard_normal(x.shape).astype("f4")
    def scale(sigma):
        v = gaussian_filter(rng.standard_normal(x.shape).astype("f4"),sigma*res/1536)
        return v/np.std(v)
    spots = scale(1.7)
    large = scale(8)
    flush = scale(28)
    c = np.empty((*x.shape,3),dtype='f4')
    c[:] = SKIN
    def glaze(weight,tint):
        c[:] += (weight*f)[...,None]*np.asarray(tint,dtype='f4')
    # Soft capillary variation, cheeks, temples, lower orbit, brow plane.
    glaze(.48*spots+.51*large+.65*flush,(.014,.005,.003))
    glaze(bell((u-42)/19)*bell((y-1731-.24*(u-42))/15),(.058,-.029,-.012))
    glaze(bell((u-62)/10)*bell((y-1763)/31),(-.067,-.031,-.012))
    eye = y-1754.4-1.47*(u-31.6)/14.72-.28*np.sign(x)
    orbit = bell((u-31)/19.7)
    glaze(orbit*bell((eye+4.9)/9.2),(-.077,-.056,-.031))
    glaze(orbit*bell((eye-7.5)/9.4),(-.108,-.078,-.040))
    glaze(bell((u-16.8)/4.6)*bell((eye+.8)/4.3),(-.059,-.064,-.039))
    brow = np.clip((u-10)/44,0.,1.)
    line = 1764.88+5.69*np.sin(brow**1.43*2.67)-2.14*brow**4
    glaze(bell((y-line-.8)/3.04)*ease(u,9,19)*ease(u,56,42),(-.245,-.143,-.081))
    glaze(orbit*bell((eye+10.8)/2.45),(.055,.033,.014))
    glaze(orbit*bell((eye+13.6)/2.3),(-.051,-.028,-.015))
    at = np.clip((u-31.6)/14.72,-.997,.997)
    lid = (y-opening(at,np.sign(x),True))
    gate = ease(np.abs(u-31.6),17.,13.5)
    glaze(gate*bell(lid/1.61),(-.154,-.097,-.065))
    glaze(gate*bell((lid-4.1+.9*at)/1.24),(-.055,-.044,-.023))
    # Deepen the glabella, lower alar crease and columella.
    glaze(bell((u-10.8)/6.1)*bell((y-1748)/19.5),(-.076,-.048,-.025))
    glaze(bell(x/14.2)*bell((y-1717)/11.1),(.035,-.022,-.011))
    glaze(bell((u-15.1)/4.44)*bell((y-1714)/6.8),(-.046,-.045,-.026))
    glaze(bell(x/15.1)*bell((y-1710-.23*u)/3.23),(-.113,-.085,-.048))
    # A cool close shave and scattered follicles on the chin and jaw.
    jaw = ease(y,1716+.44*u,1688+.1*u)*ease(y,1646,1657)
    jaw *= np.maximum(ease(u,16,45),ease(y,1698,1683))
    jaw += .64*bell((u-14.3)/10.8)*bell((y-1699+.143*u)/4.77)
    glaze(jaw,(-.061,-.024,-.005))
    glaze(np.maximum(0,-grain-1.8)*jaw,(-.107,-.066,-.029))
    glaze(bell(x/17)*bell((y-1676.9)/4.6),(-.081,-.046,-.021))
    glaze(bell((u-23.6)/4.3)*bell((y-1689)/4.4),(-.123,-.077,-.042))
    # Feather the vermilion border into the surrounding skin.
    line = y-mouth_line(x)
    amp = np.clip(1-(u/23.3)**2,.01,1)**.80
    high = amp*(5.9+1.58*bell((u/23.3-.26)/.151))
    low = amp*6.86
    lips = ease(line,-low-1.25,-low+1.73)*ease(line,high+1.54,high-1.14)*ease(u,24,20.2)
    lips *= .91+.074*np.sin(3*x+.48*line+large)+.045*spots
    glaze(lips,(-.071,-.112,-.057))
    glaze(lips*ease(line,-1.3,2.7),(-.119,-.067,-.045))
    glaze(bell(line/1.34)*ease(u,24,18),(-.113,-.071,-.048))
    freckles = np.maximum(0,spots-2.04)*bell((y-1731)/19.6)
    glaze(freckles,(-.11,-.066,-.048))
    glaze(.73*grain+.49*spots,(.018,.010,.007))
    rough = .475+.037*grain+.02*large-.063*lips-.058*bell(x/16.)*bell((y-1725)/29)
    return c,np.clip(rough,.28,.67)


def maps(dest,res=1536):
    dest.mkdir(parents=True,exist_ok=True)
    colour,rough = complexion(res)
    save_rgb(dest/"Complexion_dye.png",colour)
    save_rgb(dest/"Complexion_roughness.png",rough)
    save_rgb(dest/"Iris_dye.png",iris(512))
    y = 1170.-480.*(np.arange(res)[:,None]+.5)/res
    a = 3.46*((np.arange(res//2)[None,:]+.5)/(res//2)-.5)
    rng = np.random.default_rng(5840)
    grain = rng.standard_normal((res,res//2))
    spots = gaussian_filter(grain,.92)
    tan = gaussian_filter(grain,6)
    c = np.zeros((*grain.shape,3),dtype="f4")
    c[:] = SKIN
    c += (.019*grain+.026*spots+.17*tan)[...,None]*[1.,.7,.56]
    c -= (ease(y,1112,1045)+.36*ease(y,851,827))[...,None]*[.064,.048,.028]
    c -= (.38*vessels(a,y,1)+.23*vessels(a,y,-1))[...,None]*[.092,.017,.004]
    c -= (bell((y-811)/12)+.8*bell((y-779)/7)+.54*bell((y-749)/6))[...,None]*[-.031,.023,.018]
    c -= np.maximum(0,spots-.66)[...,None]*[.15,.083,.052]
    # The forearm overlaps the untextured upper arm under the rolled
    # sleeve. Blend the grain, veins and tan into its base colour in
    # bind-pose coordinates so the transition follows elbow flexion.
    c = SKIN + (c-SKIN)*ease(y,1054.,980.)[...,None]
    save_rgb(dest/"Arm_dye.png",c)
