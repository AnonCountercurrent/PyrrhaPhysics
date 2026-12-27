"""Integrate a warp and weft field over the shaped garment in millimetres."""
import numpy as np
from scipy.sparse import coo_matrix,diags
from scipy.sparse.linalg import spsolve
from surface_net import unit,length,dot
from knit import axis,torso,arm_mask


def layout(base,t):
    """Open the back of each tube. The collar is a separately knitted band."""
    x,y,z = base[t].mean(axis=1).T
    sleeve = (np.abs(x)>166+.32*(y-1380).clip(0)+.00072*(y-1455).clip(0)**2)&(y<1540)
    chart = np.where(sleeve,1+(x<0).astype(int),np.where(y>1585,3,0))
    x,y,z = np.moveaxis(base[t],2,0)
    cx,rx,rz,cz = axis(y,np.sign(x))
    width,d,center = np.moveaxis(torso(y),2,0)
    u = np.where(sleeve[:,None],(x-cx*np.sign(x))/rx,x/width)
    v = np.where(sleeve[:,None],(z-cz)/rz,(z-center)/d)
    angle = np.arctan2(u,v)
    seam = np.ptp(angle,axis=1)>np.pi
    split = (angle<0)&seam[:,None]
    phi = np.where(split,angle+2*np.pi,angle)
    ids = (chart[:,None]*2+split)*len(base)+t
    key,idx = np.unique(ids,return_inverse=True)
    return idx.reshape(-1,3),key%len(base),phi,key//(2*len(base))


def uv_pattern(p,t,base,repeat_mm=32.0):
    """Solve least squares edge lengths along two tangent directions.

    One UV index per material vertex except along chart boundaries. A few
    saddle/cap faces with ill-conditioned charts are given their own
    positive, isometric tangent plane, leaving physical connectivity intact.
    """
    indices,vertices,phi,charts = layout(base,t)
    a,b,c = p[t.T]
    n = unit(np.cross(b-a,c-a))
    right = unit(np.cross([0,1.,0],n))
    up = unit(np.cross(n,right))
    sides = p[t[:,[1,2,0]]]-p[t]
    target = np.stack([np.einsum("ijk,ik->ij",sides,v) for v in (right,up)],axis=2)
    # A tiny screening term fixes the free translation of each component.
    ids,jds = indices.ravel(),indices[:,[1,2,0]].ravel()
    size = len(vertices)
    edges = coo_matrix((np.ones(len(ids)),(ids,jds)),shape=(size,size)).tocsr()
    neighbors = edges+edges.T
    degree = np.asarray(neighbors.sum(axis=1)).ravel()
    lengths = np.where(charts==0,131,np.where(charts==3,61,54))
    anchor = np.column_stack([np.bincount(ids,phi.ravel())/np.bincount(ids)*lengths,base[vertices,1]])
    screen = 1e-5
    matrix = diags(degree+screen)-neighbors
    rhs = np.column_stack([np.bincount(jds,r)-np.bincount(ids,r) for r in target.reshape(-1,2).T])
    uv = spsolve(matrix.tocsc(),rhs+screen*anchor)
    q = uv[indices]
    phase = q[:,[1,2,0]]-q
    ratios = np.linalg.norm(phase,axis=2)/np.linalg.norm(sides,axis=2)
    scale = (phase[:,0,0]*phase[:,1,1]-phase[:,0,1]*phase[:,1,0])/length(np.cross(b-a,c-a))
    bad = (scale<.39)|(scale>2.2)|(ratios.min(axis=1)<.43)|(ratios.max(axis=1)>1.9)
    if bad.any():
        adjusted = np.cumsum(target[bad],axis=1)[:,[2,0,1]]
        adjusted += q[bad].mean(axis=1,keepdims=True)-adjusted.mean(axis=1,keepdims=True)
        indices[bad] = len(uv)+np.arange(3*bad.sum()).reshape(-1,3)
        uv = np.row_stack([uv,adjusted.reshape(-1,2)])
    keep,inverse = np.unique(indices,return_inverse=True)
    uv,indices = uv[keep]/repeat_mm,inverse.reshape(-1,3)
    v = np.diff(uv.astype('f4')[indices],axis=1)
    det = v[:,0,0]*v[:,1,1]-v[:,0,1]*v[:,1,0]
    if not np.all(det>0):
        raise ValueError("A reversed or degenerate face escaped the atlas")
    print("Knitting charts",len(uv),"individual cap faces",int(bad.sum()),
          "area scale",np.percentile(scale,[0,1,50,99,100]).round(3),
          "min UV determinant",round(float(det.min()),7),flush=True)
    return uv,indices
