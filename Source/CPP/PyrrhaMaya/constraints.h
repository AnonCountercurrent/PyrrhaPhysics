#pragma once

#include "input.h"
#include "mesh_utils.h"
#include <pyrrha/wrap.h>

#include <maya/MDGModifier.h>
#include <maya/MDoubleArray.h>
#include <maya/MMatrix.h>
#include <maya/MPointArray.h>
#include <maya/MPlug.h>
#include <maya/MVector.h>

namespace pyrrha::maya
{
struct Channel
{
    MObject node, cloth, weights, topology;
    bool display = false;
    bool followsInput() const { return node == cloth; }
};

struct SurfaceBinding
{
    Indices triangles;
    unsigned vertices = 0;
    double radius = 0, offset = 0;
    std::vector<WrapPoint> anchors;
};

struct Binding
{
    MObject node, target, strength, mesh;
    Indices indices;
    MPointArray offsets;
    std::optional<SurfaceBinding> surface;
    bool hold = false;
};

struct WeightSurface
{
    std::uint32_t count = 0;
    std::string hash;
    Indices triangles, start; // first flat triangle per polygon, with end sentinel
};

Channel weightChannel(const MObject& node); // simulation inputs only
Channel editableChannel(const MObject& node);
Network weightMeshes(const Channel& channel);
WeightSurface weightSurface(const Channel& channel, const Network& n);
MDoubleArray readWeights(const Channel& channel, const std::string& topology, unsigned count);
void storeWeights(MDGModifier& edit, const Channel& channel, const std::string& hash,
                  const MDoubleArray& values);
MPlug targetSource(const MObject& node);
MObject independentMesh(const MObject& selected);
Positions goalPositions(const Binding& binding, const Indices& topology, unsigned count);
void resolveSurface(Binding& binding, unsigned count);
double driveStrength(const Binding& binding);
MVector holdNormal(const MMatrix& matrix);
MPoint holdProjection(const MPoint& point, const MPoint& anchor, const MVector& normal);
MMatrix constraintTarget(DriveChannel& info, Binding& binding);
MObject displayedPositions(const Network& n, unsigned count, const Indices& triangles);
std::vector<Binding> readDrives(Spec& spec, const Network& n, const Indices& topology, DriveMap& map);
DriveSample sampleDrives(const std::vector<Binding>& bindings, const Positions& inputs,
                         const Indices& topology, unsigned count);

MSyntax createConstraintSyntax();
void* createConstraintCommand();
MSyntax constraintDisplaySyntax();
void* constraintDisplayCommand();
MStatus stopConstraintDisplay();
MSyntax rebindConstraintSyntax();
void* rebindConstraintCommand();
MSyntax pickTargetSyntax();
void* pickTargetCommand();
MSyntax setWeightsSyntax();
void* setWeightsCommand();
void* gripCommand();
void* goalPoseSourceCommand();
}
