"""Independent tests for spherical residuals and material-detail composition."""
import numpy as np
from scipy.spatial.transform import Rotation

from pose_decode import angle, recover
from sleeve_catalog import require
from sleeve_rotation import unit, logarithm, rotate, compress, expand, combine, detail, decode


def reject(test):
    try:
        test()
    except ValueError:
        return
    raise AssertionError("Expected invalid normal data")


def run():
    z = np.array([0.,0.,1.])
    ends = unit([[0.,0.,1.],[1.e-13,0.,1.],[1.,0.,0.],[0.,1.e-6,-1.],[0.,0.,-1.]])
    logs,poles = logarithm(z,ends)
    require(poles.tolist()==[False]*4+[True] and not logs[0].any(),"Unmarked pole")
    require(np.max(abs(rotate(logs,z)-ends))<1.e-9 and np.array_equal(logs,logarithm(z,ends)[0]),
            "Pole or small-angle reconstruction")
    pair = np.array([[z,-z]])
    half,average,_,zero = combine(z[None,:],pair,logarithm(z,pair)[0],np.array([[.5,.5]]))
    require(zero[0] and np.allclose(average,z) and abs(half[0,2])<1.e-12,"Cancelled linear average")
    # Uniform vectors on both sides of the equator. Use an independent
    # quaternion implementation for the applied rotation.
    rng = np.random.default_rng(81)
    base,target,micro = unit(rng.normal(size=(3,24000,3)))
    r,flags = logarithm(base,target)
    require(not flags.any() and angle(rotate(r,base),target).max()<1.e-9,"Endpoint error")
    ref = Rotation.from_rotvec(r).apply(micro)
    require(angle(rotate(r,micro),ref).max()<1.e-9,"Incorrect axis rotation")
    neutral = rotate(logarithm(z,base)[0],micro)
    one = detail(base,r,micro,False)
    two = detail(base,r,neutral,True)
    require(angle(one,two).max()<1.e-9 and angle(detail(base,r,z,False),target).max()<1.e-9
            and angle(two,target).max()>30,"Material detail lost or neutral counted twice")
    require(angle(detail(base,np.zeros_like(r),neutral,True),neutral).max()<1.e-9,"Neutral not preserved")
    for bits,expected in ((8,1.05),(16,.004)):
        uv = compress(r,base,bits)
        estimated = rotate(expand(uv,base),base)
        require(angle(target,estimated).max()<expected,"Signed rotation precision")
    basis = np.array([[1.,0.,0.],[.39,-1.,0.],[.22,.41,1.]])
    basis = np.tile(basis,(len(base),1,1))
    actual = recover(base,basis)
    inverse = unit(np.einsum("ij,ijk->ik",actual,np.linalg.inv(basis)))
    require(np.max(angle(base,inverse))<1.e-8,"Nonorthogonal left-handed basis")
    normal = np.rint((target+1.)*(65535/2)).astype(np.uint16)
    inverted = normal.copy()
    inverted[:,1]=65535-inverted[:,1]
    require(angle(decode(inverted,True),decode(normal)).max()<1.e-9,"Green channel conversion")
    reject(lambda:decode(np.zeros((1,3),dtype=np.uint16)))
    reject(lambda:decode(normal.astype(np.uint8)))
    reject(lambda:logarithm(z,[0,0,0]))
    reject(lambda:rotate([1.,0.,np.nan],z))
    reject(lambda:compress(r,base,12))
    reject(lambda:expand(np.array([[-128,0]],dtype=np.int8),z[None,:]))
    print("Normal rotation, exceptional directions, detail and signed encoding checks passed.")


if __name__=="__main__":
    run()
