"""Test local cylindrical interpolation on a known articulated shirt."""
import numpy as np

from sleeve_catalog import require
from sleeve_blend import Corrector,smooth


class Cylinders:
    """Changes of radius and signed angle around a per-point bind axis."""
    def __init__(self, points, origin, direction, mask):
        length = np.linalg.norm(direction,axis=-1,keepdims=True)
        require(np.all(length>1.e-8),"Missing bind axis")
        axis = direction/length
        self.ids = ids = np.flatnonzero(mask>0)
        delta = points[ids]-origin[ids,None,:]
        unit = axis[ids]
        height = (delta*unit[:,None,:]).sum(axis=2)
        radial = delta-height[:,:,None]*unit[:,None,:]
        radius = np.linalg.norm(radial,axis=2)
        self.u = u = radial[:,0]/np.maximum(radius[:,0:1],1.e-10)
        self.v = v = np.cross(unit,u)
        self.x = x = (radial*u[:,None,:]).sum(axis=2)
        self.y = y = (radial*v[:,None,:]).sum(axis=2)
        self.theta = theta = np.arctan2(y,x)
        self.radius = radius
        require(np.isfinite(theta).all() and np.isfinite(radius).all(),"Invalid cylindrical coordinates")
        # Ignore points on the axis or near a half-turn. Blend back to
        # Cartesian interpolation in transition bands, in material space.
        min_rad = radius.min(axis=1)
        largest = abs(theta).max(axis=1)
        confidence = smooth((min_rad-.005)/.010)*smooth((np.deg2rad(150)-largest)/np.deg2rad(30))
        self.mask = mask[ids]*confidence
        self.info = dict(points=len(ids),minRadiusMm=float(min_rad.min()*1000),
                         maxAngle=float(np.rad2deg(largest.max())),fallback=int((confidence<1).sum()))

    def add(self,output,factors):
        w = factors[self.ids]
        r = (w*self.radius).sum(axis=1)
        angle = (w*self.theta).sum(axis=1)
        # A negative neutral weight is possible during compound motion.
        confidence = smooth((r-.005)/.010)
        x = r*np.cos(angle)-(w*self.x).sum(axis=1)
        y = r*np.sin(angle)-(w*self.y).sum(axis=1)
        output[self.ids] += (self.mask*confidence)[:,None]*(x[:,None]*self.u+y[:,None]*self.v)


class ArcCorrector(Corrector):
    def __init__(self, training, method):
        super().__init__(training)
        require(method in ("waist","torso","sleeve"),"Unknown arc method")
        self.method = method
        pattern = self.rig.low.pattern
        side,d,_ = np.asarray(pattern.tags).T
        response = np.where(side==0,0.,smooth((d-7.)/9.))
        joints = self.rig.bind[:,:3,3]
        bind = self.rig.low.bind
        targets = bind[:,None,:]+self.neutral[:,None,:]+self.delta
        n = len(bind)
        origin = np.broadcast_to(joints[1],(n,3))
        direction = np.broadcast_to(joints[1]-joints[0],(n,3))
        if method=="waist":
            self.turn = self.driver.names.index("Turn")
            targets = targets[:,[0,self.turn]]
        self.spine = Cylinders(targets,origin,direction,1.-response)
        self.charts = [self.spine]
        if method=="sleeve":
            shoulder = np.where(side==1,2,5)
            a = joints[shoulder]
            self.charts.append(Cylinders(targets,a,joints[shoulder+2]-a,response))

    def residual(self, value, local=True):
        base,blend = super().residual(value,local)
        if not local:
            return base,blend
        factors = blend.factors
        # Single-sample selection is bitwise identical to the original.
        if np.any(np.all(factors==1.,axis=0)) and np.count_nonzero(factors)==len(factors):
            return base,blend
        if self.method=="waist":
            w = factors[:,self.turn]
            factors = np.column_stack((1.-w,w))
        for chart in self.charts:
            chart.add(base,factors)
        require(np.isfinite(base).all(),"Non-finite curved result")
        return base,blend
