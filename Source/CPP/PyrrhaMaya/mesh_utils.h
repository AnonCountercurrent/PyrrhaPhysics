#pragma once

#include <pyrrha/job.h>
#include <maya/MDagPath.h>
#include <maya/MDGModifier.h>
#include <maya/MMatrix.h>

namespace pyrrha::maya
{
void requireEditableMesh(const MDagPath& path);
void assignShaders(MDGModifier& edits, const MDagPath& path, const MObject& result);
MMatrix checkedMatrix(const MMatrix& matrix);
MMatrix worldMatrix(const MPlug& source);
Positions worldPoints(const MObject& data, const MMatrix& matrix, double* rounding = nullptr);
MObject preciseMesh(const MObject& source, const std::vector<double>& values, const MMatrix& inverse);
MObject positionedMesh(const MObject& source, const Positions& values, const MMatrix& inverse,
                       const std::vector<double>& weights = {});
}
