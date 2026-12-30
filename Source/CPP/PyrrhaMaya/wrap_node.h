#pragma once

#include "input.h"
#include <pyrrha/wrap_codec.h>

#include <maya/MPxNode.h>
#include <maya/MMatrix.h>
#include <maya/MTypeId.h>

namespace pyrrha::maya
{
struct WrapNode final : MPxNode
{
    inline static const MTypeId id{0x0007a516}; // disposable development scenes
    inline static constexpr auto name = "pyrWrap";
    inline static MObject cloth, resultShape, driver, driverMatrix, driverStatus, driverId;
    inline static MObject input, matrix, ownerId, targetId, resultId, cacheId, sourceParent, targetParent;
    inline static MObject sourceTopology, targetTopology, records, checksum, weights;
    inline static MObject bindFrame, distance, ambiguity, direction, method, enabled, envelope;
    inline static MObject contactMode, bodyList, bodyMesh, bodyMatrix, clearance, limit;
    inline static MObject output, rawOutput, revision, status, contactState, contactReport;

    static void* create() { return new WrapNode; }
    static MStatus initialize();
    MStatus compute(const MPlug& plug, MDataBlock& data) override;
};

struct WrapMesh
{
    Positions xyz;
    Indices counts, corners;
    PolygonView view() const { return {xyz,counts,corners}; }
};

WrapBinding readWrapBinding(MObject recordData, const MString& checksum,
                            const MString& source, const MString& target);
WrapMesh readWrapMesh(const MObject& data, const MMatrix& matrix);
void requireIndependentTarget(const MObject& shape);
void* bindWrapCommand();
void* wrapAnchorsCommand();
MSyntax bindWrapSyntax();
void* unbindWrapCommand();
MSyntax unbindWrapSyntax();
}
