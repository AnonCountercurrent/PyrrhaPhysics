"""Three local controls for the shirt study. This stage performs no contact projection."""
from dataclasses import dataclass

import numpy as np

from sleeve_kinematics import SAMPLES, angles, transform
from sleeve_catalog import require

MAX_ANGLES = np.array([120.,32.,32.])
FADE = np.array([15.,10.,10.])


def smooth(v):
    t = np.clip(v,0.,1.)
    return t*t*(3.-2.*t)


def material_regions(pattern):
    side,d,_ = np.asarray(pattern.tags).T
    x,y,_ = np.asarray(pattern.points).T
    # Locality is defined before posing, including the vertices shared by
    # the trunk and sleeve. Never infer a patch from posed spatial distance.
    arm = np.where(side==1,1.,np.where(side==0,smooth((x-5.)/13.)*smooth((y-109.)/22.),0.))
    flex = np.where(side==1,smooth((d-7.)/15.),0.)
    return np.column_stack([flex,arm-flex,1.-arm])


@dataclass(frozen=True)
class Blend:
    factors: np.ndarray
    outside: tuple
    support: float


class Driver:
    def __init__(self, names):
        require(tuple(names)==tuple(n for n in SAMPLES if n in names) and
                (set(names)==set(SAMPLES) or set(names)==set(SAMPLES)-{"Flex90"}),
                "Invalid driver order")
        self.names = tuple(names)
        self.knots = []
        for axis in range(3):
            entries = [(0.,0)] + [(SAMPLES[n][axis],i) for i,n in enumerate(names) if SAMPLES[n][axis]]
            self.knots.append(tuple(sorted(entries)))

    def blend(self, value, regions=None):
        """Return affine coefficients over neutral and absolute samples."""
        degrees = angles(value)
        require(max(abs(degrees))<=180.,"Expected signed short angles in degrees")
        clamped = np.clip(degrees,0.,MAX_ANGLES)
        excess = np.abs(degrees-clamped)
        outside = tuple(int(i) for i in np.flatnonzero(excess))
        support = float(np.prod(1.-smooth(excess/FADE)))
        amount = clamped/MAX_ANGLES
        if regions is None:
            gains = np.ones((1,3))
        else:
            regions = np.asarray(regions)
            require(regions.ndim==2 and regions.shape[1]==3 and (regions>=0).all() and
                    np.max(abs(regions.sum(axis=1)-1.))<1.e-6,"Invalid material regions")
            # A single active axis always uses the entire learned response.
            # Other active axes gradually restrict it to its home region.
            conflict = np.array([max(amount[(i+1)%3],amount[(i+2)%3]) for i in range(3)])
            gains = 1.-smooth(conflict)*(1.-regions)
        w = np.zeros((len(gains),len(self.names)))
        for j,entries in enumerate(self.knots):
            for (a,left),(b,right) in zip(entries,entries[1:]):
                if clamped[j]<=b:
                    t = (clamped[j]-a)/(b-a)
                    if left:
                        w[:,left] += support*gains[:,j]*(1.-t)
                    w[:,right] += support*gains[:,j]*t
                    break
        w[:,0] = 1.-w[:,1:].sum(axis=1)
        return Blend(w,outside,support)


class Corrector:
    def __init__(self, training):
        self.rig = training.rig
        self.driver = Driver(training.names)
        self.regions = material_regions(training.rig.low.pattern)
        self.neutral = training.local["Neutral"]
        self.delta = np.stack([training.local[n]-self.neutral for n in training.names],axis=1)

    def residual(self, value, local=True):
        blend = self.driver.blend(value,self.regions if local else None)
        return self.neutral+np.sum(blend.factors[:,:,None]*self.delta,axis=1),blend

    def apply(self, value, skin, rotations, local=True):
        offset,blend = self.residual(value,local)
        return skin+transform(rotations,offset),blend

    def at(self,value,local=True):
        skin,r,body = self.rig.at(value)
        y,blend = self.apply(value,skin,r,local)
        return y,skin,body,blend
