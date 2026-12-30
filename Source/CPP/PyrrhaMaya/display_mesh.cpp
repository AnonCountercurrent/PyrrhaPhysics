#include "display_mesh.h"
#include "mesh_utils.h"
#include "scene.h"

#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MFnDagNode.h>

namespace pyrrha::maya
{
DisplayMesh triangulate(const MObject& data, const MMatrix& matrix)
{
    MStatus status;
    MFnMesh fn(data,&status);
    check(status,"Read displayed mesh");
    DisplayMesh mesh;
    mesh.xyz = worldPoints(data,matrix,&mesh.rounding);
    MIntArray counts, ids;
    check(fn.getTriangles(counts,ids),"Read actual display triangles");
    for(unsigned i=0; i<counts.length(); ++i)
    {
        if(counts[i]<=0) throw std::runtime_error("Missing target tessellation.");
        for(int j=0; j<counts[i]; ++j) mesh.polygons.push_back(i);
    }
    if(ids.length()!=mesh.polygons.size()*3)
        throw std::runtime_error("Unexpected target tessellation.");
    for(unsigned j=0; j<ids.length(); ++j) mesh.indices.push_back(ids[j]);
    return mesh;
}

MMatrix rigidMatrix(const MObject& transform)
{
    if(transform.isNull()) return MMatrix::identity;
    if(!transform.hasFn(MFn::kTransform) || MFnDagNode(transform).isInstanced(true))
        throw std::invalid_argument("Use one uninstanced rigid reference transform.");
    return requireRigid(worldMatrix(plug(transform,"worldMatrix").elementByLogicalIndex(0)));
}

MMatrix requireRigid(const MMatrix& matrix)
{
    checkedMatrix(matrix);
    if(std::abs(matrix.det3x3()-1)>1e-7)
        throw std::invalid_argument("A reference cannot be mirrored or scaled.");
    for(unsigned i=0; i<3; ++i)
        for(unsigned j=i; j<3; ++j)
        {
            double dot = 0;
            for(unsigned k=0; k<3; ++k) dot += matrix[i][k]*matrix[j][k];
            if(std::abs(dot-(i==j ? 1.0 : 0.0))>1e-7)
                throw std::invalid_argument("A reference cannot have scale or shear.");
        }
    return matrix;
}
}
