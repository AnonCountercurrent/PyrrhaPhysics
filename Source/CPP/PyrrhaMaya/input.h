#pragma once

#include <pyrrha/job.h>

#include <maya/MObject.h>
#include <maya/MPlug.h>
#include <maya/MSyntax.h>
#include <maya/MString.h>
#include <maya/MArgDatabase.h>

namespace pyrrha::maya
{
struct Network
{
    MObject solver, cloth, cache, input, parent, result;
};

struct ContactMesh
{
    MObject node, input, parent;
    Indices topology;
};

std::vector<ContactMesh> readColliders(Spec& spec, const Network& n);
Positions sampleCollider(const MObject& node, const Collider& spec, const Indices& triangles);
MObject sceneSolver();
MPlug displayMeshSource(const MObject& shape);
void requireOutputLink(const MPlug& driver, const MObject& shape);
MString clothArgument(const MArgDatabase& flags);
Network network(const MString& requested);
void* selectionCommand();
MSyntax clothSyntax();
MSyntax attachSyntax();
MSyntax blendSubstepsSyntax();
void* blendSubstepsCommand();
Spec settings(const Network& nodes);
Indices meshIndices(const MObject& data, std::uint32_t& vertices);
MObject inputMesh(const Network& nodes);
fs::path projectRoot();

void readPhysics(Spec& spec, const Network& n, const Indices& topology,
                 std::uint32_t peerVertices = 0);
MObject materialFor(const MObject& cloth);
void readMaterial(Physics& physics, const MObject& cloth);
MSyntax materialSyntax();
void* materialCommand();
Indices selectedVertices(const Network& n);
MSyntax bindRestSyntax();
void* bindRestCommand();
MSyntax setFixedVerticesSyntax();
void* setFixedVerticesCommand();
void* previewMeshCommand();
void* validateCommand();
MSyntax validateSyntax();
void* inspectLayersCommand();
void* probeFramesCommand();
void* probeTargetsCommand();
MSyntax inspectLayersSyntax();
void* inspectSupportCommand();
MSyntax inspectSupportSyntax();
void* captureCommand();
MSyntax captureSyntax();
void closeCapture();
void refreshPlaybackRoot();
void validateCacheTarget(const Result& result, const std::string& clothId, const MObject& mesh);
fs::path contactResultPath(const MString& path);
fs::path mountedResultPath(const MString& path);
void* reviewCommand();
}
