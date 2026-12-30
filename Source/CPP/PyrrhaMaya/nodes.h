#pragma once

#include <maya/MPxNode.h>
#include <maya/MTypeId.h>

namespace pyrrha::maya
{
// Development IDs for disposable scenes. Obtain an assigned block before distribution.
struct Solver final : MPxNode
{
    inline static const MTypeId id{0x0007a510};
    inline static constexpr auto name = "pyrSolver";
    enum Prediction : short { Off = 0, On = 1, Automatic = 2 };
    inline static MObject start, end, substeps, gravity, preconditioner, velocityPrediction, strictConvergence, extendNewtonLimit;
    static void* create() { return new Solver; }
    static MStatus initialize();
};

struct Cloth final : MPxNode
{
    inline static const MTypeId id{0x0007a511};
    inline static constexpr auto name = "pyrCloth";
    inline static MObject solver, input, matrix, material, requiresMaterial;
    inline static MObject contactPairs, pairCollider, pairFriction;
    inline static MObject followStrength, followWeights, followTopology, selfContact, initialization;
    inline static MObject restFrame, restTopology, fixed, noFixed, density, thickness, stretch, shear, bending;
    static void* create() { return new Cloth; }
    static MStatus initialize();
};

struct Constraint final : MPxNode
{
    inline static const MTypeId id{0x0007a515};
    inline static constexpr auto name = "pyrConstraint";
    inline static MObject cloth, ownerId, kind, bindFrame, topology, weights, strength, muteStrength;
    inline static MObject target, targetId, targetMesh, bindInverse, bindPositions;
    inline static MObject surfaceRecords, surfaceChecksum, slideRadius, surfaceOffset, grabStiffness;
    enum Kind : short { Pin, Attach, Grab, Goal, Surface, Hold };
    static void* create() { return new Constraint; }
    static MStatus initialize();
};

struct StitchNode final : MPxNode
{
    inline static const MTypeId id{0x0007a518};
    inline static constexpr auto name = "pyrStitch";
    inline static MObject clothA, clothB, ownerA, ownerB, topologyA, topologyB, verticesA, verticesB;
    inline static MObject arcA, arcB;
    inline static MObject enabled, reverseB, stiffness, gap, delay, closeTime, zip, hold;
    static void* create() { return new StitchNode; }
    static MStatus initialize();
};

struct Material final : MPxNode
{
    inline static const MTypeId id{0x0007a514};
    inline static constexpr auto name = "pyrMaterial";
    inline static MObject density, stretch, shear, bending;
    inline static MObject bendPlasticity, bendYieldCurvature, bendMaxAngle, bendFlowSeconds;
    static void* create() { return new Material; }
    static MStatus initialize();
};

struct ColliderNode final : MPxNode
{
    inline static const MTypeId id{0x0007a513};
    inline static constexpr auto name = "pyrCollider";
    inline static MObject solver, input, matrix, radius, strength, enabled, friction, selfContact;
    static void* create() { return new ColliderNode; }
    static MStatus initialize();
};

struct Cache final : MPxNode
{
    inline static const MTypeId id{0x0007a512};
    inline static constexpr auto name = "pyrCache";
    inline static MObject cloth, resultShape, input, time, inverse, path, identity, checksum, substepsHash, group, enabled;
    inline static MObject blendSubsteps, output, status, sampleFrame, sampleRate, nextFrame, sampleWeight;
    static void* create() { return new Cache; }
    static MStatus initialize();
    MStatus compute(const MPlug& plug, MDataBlock& data) override;
};

void* createClothCommand();
void* createColliderCommand();
void* attachCommand();
void* attachLayersCommand();
void* detachLayersCommand();
MStatus startWorkspaceWatch();
void stopWorkspaceWatch();
}
