#pragma once

#include <pyrrha/clearance.h>
#include <maya/MMatrix.h>
#include <maya/MObject.h>

namespace pyrrha::maya
{
struct DisplayMesh
{
    Positions xyz;
    double rounding = 0;
    Indices indices, polygons;

    SurfaceView view() const { return {xyz,indices}; }
};

DisplayMesh triangulate(const MObject& data, const MMatrix& matrix);
MMatrix requireRigid(const MMatrix& matrix);
MMatrix rigidMatrix(const MObject& transform);
void verifyDisplaySample(const std::string& options, int frame, const std::string& key);
void* displayCommand();
}
