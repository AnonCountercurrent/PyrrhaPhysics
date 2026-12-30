#include "mesh_utils.h"
#include "scene.h"

#include <maya/MFnDagNode.h>
#include <maya/MFnMatrixData.h>
#include <maya/MFnMesh.h>
#include <maya/MFnMeshData.h>
#include <maya/MIntArray.h>
#include <maya/MObjectArray.h>
#include <maya/MPointArray.h>

#include <algorithm>
#include <cmath>

namespace pyrrha::maya
{
void requireEditableMesh(const MDagPath& path)
{
    for(auto node : {path.node(), path.transform()})
    {
        MFnDagNode fn(node);
        if(fn.isFromReferencedFile() || fn.isLocked() || fn.isIntermediateObject())
            throw std::runtime_error("Choose an editable, non-intermediate mesh.");
    }
    const auto intermediate = plug(path.node(), "intermediateObject");
    if(intermediate.isLocked() || intermediate.isDestination())
        throw std::runtime_error("The shape's intermediate state must be editable.");
}

// Copy shading membership without moving the original shape out of its sets.
void assignShaders(MDGModifier& edits, const MDagPath& path, const MObject& result)
{
    MObjectArray shaders;
    MIntArray faces;
    check(MFnMesh(path).getConnectedShaders(0, shaders, faces), "Read shading sets");
    const MString target = MFnDagNode(result).fullPathName();
    // A single shading engine may cover only part of a mesh.
    bool whole = shaders.length() == 1 && faces.length() > 0;
    for(unsigned j = 0; whole && j < faces.length(); ++j)
        whole = faces[j] == 0;
    for(unsigned i = 0; i < shaders.length(); ++i)
    {
        MString cmd = MString("sets -edit -forceElement \"") +
                      MFnDependencyNode(shaders[i]).name() + "\"";
        if(whole)
            cmd += MString(" \"") + target + "\"";
        else
        {
            bool assigned = false;
            for(unsigned j = 0; j < faces.length(); ++j)
            {
                if(faces[j] != static_cast<int>(i)) continue;
                const auto begin = j;
                while(j+1 < faces.length() && faces[j+1] == static_cast<int>(i)) ++j;
                cmd += MString(" \"") + target + ".f[" + static_cast<int>(begin)
                    + ":" + static_cast<int>(j) + "]\"";
                assigned = true;
            }
            if(!assigned) continue;
        }
        check(edits.commandToExecute(cmd), "Assign shading set");
    }
}

MMatrix worldMatrix(const MPlug& source)
{
    MStatus status;
    auto data = source.asMObject(&status);
    check(status, "Read transform input");
    auto matrix = MFnMatrixData(data).matrix(&status);
    check(status, "Read world matrix");
    return checkedMatrix(matrix);
}

MMatrix checkedMatrix(const MMatrix& matrix)
{
    // Maya may represent a zero scale with a tiny non-zero value. Test the
    // linear part relative to its largest coefficient, independently of translation.
    double size = 0;
    for(unsigned i = 0; i < 4; ++i)
        for(unsigned j = 0; j < 4; ++j)
        {
            if(!std::isfinite(matrix[i][j])) throw std::runtime_error("Non-finite transform.");
            if(i < 3 && j < 3) size = std::max(size, std::abs(matrix[i][j]));
        }
    const double det = matrix.det3x3();
    if(!std::isfinite(det) || size < 1e-10 || std::abs(det) <= 1e-10 * size * size * size)
        throw std::runtime_error("Invalid or singular transform.");
    return matrix;
}

Positions worldPoints(const MObject& data, const MMatrix& matrix, double* rounding)
{
    MPointArray points;
    check(MFnMesh(data).getPoints(points, MSpace::kObject), "Get mesh points");
    Positions sample(points.length() * 3ull);
    double maxError2 = 0;
    for(unsigned i = 0; i < points.length(); ++i)
    {
        const MPoint world = points[i] * matrix;
        double error2 = 0;
        for(unsigned axis = 0; axis < 3; ++axis)
        {
            const double metres = world[axis] * 0.01;
            const auto value = static_cast<float>(metres);
            sample[i * 3ull + axis] = value;
            if(rounding) error2 += (metres-value)*(metres-value);
        }
        if(rounding) maxError2 = std::max(maxError2,error2);
    }
    if(rounding) *rounding = std::sqrt(maxError2);
    return sample;
}

template<class T>
static MObject writeMesh(const MObject& source, const T& values, const MMatrix& inverse,
                       const std::vector<double>& weights)
{
    if(inverse.isSingular()) throw std::runtime_error("Singular parent transform.");
    MPointArray points;
    const bool keepOriginal = std::find(weights.begin(),weights.end(),0.0)!=weights.end();
    if(keepOriginal)
    {
        check(MFnMesh(source).getPoints(points,MSpace::kObject),"Read zero-weight points");
        if(weights.size()!=points.length() || values.size()!=3ull*points.length())
            throw std::runtime_error("Wrong target point count.");
    }
    else points.setLength(static_cast<unsigned>(values.size() / 3));
    for(unsigned i = 0; i < points.length(); ++i)
    {
        if(keepOriginal && weights[i]==0) continue;
        auto j = 3ull * i;
        auto local = MPoint(values[j] * 100.0, values[j+1] * 100.0, values[j+2] * 100.0) * inverse;
        if(!std::isfinite(local.x) || !std::isfinite(local.y) || !std::isfinite(local.z))
            throw std::runtime_error("Invalid transform.");
        points[i] = local;
    }
    MStatus status;
    auto data = MFnMeshData().create(&status);
    check(status, "Create mesh data");
    MFnMesh mesh;
    auto copy = mesh.copy(source, data, &status);
    check(status, "Copy source mesh");
    check(mesh.setObject(copy), "Select mesh copy");
    check(mesh.setPoints(points, MSpace::kObject), "Set cached positions");
    return data;
}

MObject positionedMesh(const MObject& source, const Positions& values, const MMatrix& inverse,
                       const std::vector<double>& weights)
{
    return writeMesh(source,values,inverse,weights);
}

MObject preciseMesh(const MObject& source, const std::vector<double>& values, const MMatrix& inverse)
{
    return writeMesh(source,values,inverse,{});
}
}
