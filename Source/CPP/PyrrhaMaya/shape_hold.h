#pragma once

#include <maya/MPxNode.h>
#include <maya/MTypeId.h>

namespace pyrrha::maya
{
struct ShapeHold final : MPxNode
{
    inline static const MTypeId id{0x0007a519}; // development only
    inline static constexpr auto name = "pyrShapeHold";
    inline static MObject input, parentMatrix, reference, time, resultShape;
    inline static MObject cacheHash, manifest, upstream, wrapKey;
    inline static MObject recipe, samples, checksum, enabled, approval;
    inline static MObject output, status, mix;

    static void* create() { return new ShapeHold; }
    static MStatus initialize();
    MStatus compute(const MPlug& plug, MDataBlock& data) override;
};

void* holdPlanCommand();
}
