"""Relative normal rotations in the receiver tangent coordinate system."""
import numpy as np

from sleeve_catalog import require


def length(v):
    return np.linalg.norm(v,axis=-1)


def unit(v):
    v = np.asarray(v,dtype=float)
    require(v.ndim>=1 and v.shape[-1]==3 and np.isfinite(v).all(),"Invalid direction")
    norm = length(v)
    require(np.isfinite(norm).all() and (norm>1.e-10).all(),"Vanishing direction")
    return v/norm[...,None]


def orthogonal(n):
    ref = np.eye(3)[np.argmin(abs(n),axis=-1)]
    return unit(np.cross(n,ref))


def decode(codes, green=False):
    codes = np.asarray(codes)
    require(codes.dtype==np.uint16 and codes.shape[-1]==3,"Expected linear RGB16")
    # Compare symmetric components exactly, even across a sign change.
    v = (2.*codes.astype(float)-65535.)/65535.
    if green:
        v[...,1] *= -1.
    require((abs(length(v)-1.)<.00005).all(),"Expected a unit normal map")
    return unit(v)


def logarithm(start, end):
    """Shortest rotation vector. Flag the non-unique antipodal case."""
    a,b = np.broadcast_arrays(unit(start),unit(end))
    normal = np.cross(a,b)
    sine = length(normal)
    cosine = np.clip((a*b).sum(axis=-1),-1.,1.)
    axis = normal/np.maximum(sine,1.e-14)[...,None]
    pole = (sine<1.e-10)&(cosine<0.)
    if np.any(pole):
        axis[pole] = orthogonal(a[pole])
    return axis*np.arctan2(sine,cosine)[...,None],pole


def rotate(rotation, vector):
    """Apply an axis times angle using a stable small-angle Rodrigues form."""
    r = np.asarray(rotation,dtype=float)
    require(r.shape[-1]==3 and np.isfinite(r).all(),"Invalid rotation")
    v = unit(vector)
    theta = length(r)
    require(np.max(theta)<=16.*np.pi,"Rotation outside test range")
    a = np.sinc(theta/np.pi)
    b = .5*np.sinc(theta/(2.*np.pi))**2
    turn = np.cross(r,v)
    return unit(v+a[...,None]*turn+b[...,None]*np.cross(r,turn))


def compact_axes(base):
    # The tie break is the first channel with smallest absolute neutral
    # component. Decode each texel's coordinates before filtering.
    u = orthogonal(base)
    return u,unit(np.cross(base,u))


def compress(logs, base, bits):
    require(bits in (8,16),"Unsupported signed residual")
    a,b = compact_axes(base)
    relative = np.stack([(logs*a).sum(axis=-1),(logs*b).sum(axis=-1)],axis=-1)
    peak = (1<<(bits-1))-1
    return np.rint(np.clip(relative/np.pi,-1.,1.)*peak).astype("<i2" if bits==16 else "i1")


def expand(codes, base):
    require(codes.dtype in (np.int8,np.int16) and codes.shape[-1]==2,"Bad rotation codes")
    peak = np.iinfo(codes.dtype).max
    require((codes>=-peak).all(),"Invalid reserved rotation code")
    a,b = compact_axes(base)
    x = codes.astype(float)*(np.pi/peak)
    return x[...,0:1]*a+x[...,1:2]*b


def detail(base, rotation, texture, includes_neutral):
    """The input is either a detail in the flat frame or already neutral-shaded."""
    if not includes_neutral:
        texture = rotate(logarithm([0.,0.,1.],base)[0],texture)
    return rotate(rotation,texture)


def combine(base, directions, rotations, weights):
    require(weights.shape==directions.shape[:-1]==rotations.shape[:-1] and
            np.isfinite(weights).all() and (abs(weights.sum(axis=1)-1.)<1.e-6).all(),
            "Invalid pose weights")
    total = np.einsum("ij,ijk->ik",weights,rotations)
    direction = rotate(total,base)
    naive = np.einsum("ij,ijk->ik",weights,directions)
    zero = length(naive)<1.e-7
    naive[zero]=base[zero]
    return direction,unit(naive),total,zero
