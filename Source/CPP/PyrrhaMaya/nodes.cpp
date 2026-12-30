#include "nodes.h"
#include <pyrrha/job.h>
#include <pyrrha/drive.h>

#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MFnEnumAttribute.h>
#include <maya/MFnCompoundAttribute.h>
#include <maya/MFnMatrixAttribute.h>
#include <maya/MFnMessageAttribute.h>
#include <maya/MFnNumericAttribute.h>
#include <maya/MFnTypedAttribute.h>
#include <maya/MFnUnitAttribute.h>
#include <maya/MPlug.h>

namespace pyrrha::maya
{
MStatus Solver::initialize()
{
    MFnNumericAttribute number;
    start = number.create("startFrame", "start", MFnNumericData::kInt, 1);
    number.setChannelBox(true);
    end = number.create("endFrame", "end", MFnNumericData::kInt, 120);
    number.setChannelBox(true);
    substeps = number.create("substeps", "sbs", MFnNumericData::kInt, Physics{}.substeps);
    number.setMin(1);
    number.setMax(128);
    number.setConnectable(false);
    gravity = number.create("gravityY", "gry", MFnNumericData::kDouble, defaultGravityY);
    number.setConnectable(false);
    MFnEnumAttribute method;
    velocityPrediction = method.create("velocityPrediction", "vpr", Automatic);
    method.addField("Off", Off);
    method.addField("On", On);
    method.addField("Auto", Automatic);
    method.setConnectable(false);
    preconditioner = method.create("femPreconditioner", "fpc", 0);
    method.addField("Diagonal", 0);
    method.addField("MAS", 1);
    method.setConnectable(false);
    strictConvergence = number.create("strictConvergence", "scv", MFnNumericData::kBoolean, false);
    number.setConnectable(false);
    extendNewtonLimit = number.create("extendNewtonLimit", "enl", MFnNumericData::kBoolean, false);
    number.setConnectable(false);
    for(auto attr : {start, end, substeps, gravity, preconditioner, velocityPrediction, strictConvergence,
                     extendNewtonLimit})
    {
        MStatus result = addAttribute(attr);
        if(!result) return result;
    }
    return MS::kSuccess;
}

namespace
{
MObject storedData(const char* name, const char* shortName, MFnData::Type type)
{
    MFnTypedAttribute attr;
    auto obj = attr.create(name, shortName, type);
    attr.setHidden(true);
    attr.setConnectable(false);
    return obj;
}

MObject influence(const char* name, const char* shortName)
{
    MFnNumericAttribute attr;
    auto obj = attr.create(name, shortName, MFnNumericData::kDouble, 0.0);
    attr.setMin(0.0);
    attr.setMax(1.0);
    attr.setKeyable(true);
    return obj;
}

MObject parameter(const char* name, const char* shortName, double value, bool hidden = false)
{
    MFnNumericAttribute number;
    auto attr = number.create(name, shortName, MFnNumericData::kDouble, value);
    number.setMin(1e-12);
    number.setConnectable(false);
    number.setHidden(hidden);
    return attr;
}
}

MStatus Constraint::initialize()
{
    MFnMessageAttribute link;
    cloth = link.create("cloth", "cl");
    ownerId = storedData("boundClothId", "bci", MFnData::kString);
    MFnEnumAttribute mode;
    kind = mode.create("constraintType", "ct", Pin);
    mode.addField("Pin", Pin);
    mode.addField("Attach", Attach);
    mode.addField("Grab", Grab);
    mode.addField("Goal", Goal);
    mode.addField("Surface", Surface);
    mode.addField("Hold", Hold);
    mode.setConnectable(false);
    MFnNumericAttribute number;
    bindFrame = number.create("bindFrame", "bf", MFnNumericData::kDouble, 0.0);
    number.setConnectable(false);
    strength = influence("strength", "str");
    muteStrength = number.create("muteStrength", "mstr", MFnNumericData::kBoolean, false);
    number.setConnectable(false);
    topology = storedData("boundTopology", "btp", MFnData::kString);
    weights = storedData("weights", "wts", MFnData::kDoubleArray);
    bindPositions = storedData("bindPositions", "bpo", MFnData::kPointArray);
    targetId = storedData("boundTargetId", "bti", MFnData::kString);
    surfaceRecords = storedData("surfaceRecords", "sfr", MFnData::kIntArray);
    surfaceChecksum = storedData("surfaceChecksum", "sch", MFnData::kString);
    grabStiffness = number.create("grabStiffness", "gstf", MFnNumericData::kDouble, 1.0);
    number.setMin(1.0);
    number.setMax(maxGrabStiffness);
    number.setConnectable(false);
    slideRadius = number.create("slideRadiusMm", "slr", MFnNumericData::kDouble, 0.0);
    number.setMin(0.0);
    number.setMax(1e6);
    number.setConnectable(false);
    surfaceOffset = number.create("surfaceOffsetMm", "sfo", MFnNumericData::kDouble, 0.0);
    number.setMin(-1e6);
    number.setMax(1e6);
    number.setConnectable(false);
    MFnMatrixAttribute matrix;
    MFnTypedAttribute mesh;
    targetMesh = mesh.create("targetMesh", "tme", MFnData::kMesh);
    mesh.setStorable(false);
    mesh.setHidden(true);
    target = matrix.create("targetMatrix", "tmx");
    matrix.setStorable(false);
    bindInverse = matrix.create("bindInverse", "binv");
    matrix.setHidden(true);
    matrix.setConnectable(false);
    for(auto attr : {cloth, ownerId, kind, bindFrame, topology, weights, strength, muteStrength,
                     target, targetId, targetMesh, bindInverse, bindPositions, surfaceRecords,
                     surfaceChecksum, slideRadius, surfaceOffset, grabStiffness})
    {
        auto result = addAttribute(attr);
        if(!result) return result;
    }
    return MS::kSuccess;
}

MStatus StitchNode::initialize()
{
    const Stitch defaults;
    MFnMessageAttribute link;
    clothA = link.create("clothA", "cla");
    clothB = link.create("clothB", "clb");
    ownerA = storedData("boundClothA", "bca", MFnData::kString);
    ownerB = storedData("boundClothB", "bcb", MFnData::kString);
    topologyA = storedData("boundTopologyA", "bta", MFnData::kString);
    topologyB = storedData("boundTopologyB", "btb", MFnData::kString);
    verticesA = storedData("verticesA", "vta", MFnData::kIntArray);
    verticesB = storedData("verticesB", "vtb", MFnData::kIntArray);
    MFnNumericAttribute number;
    arcA = storedData("boundArcA", "baa", MFnData::kIntArray);
    arcB = storedData("boundArcB", "bab", MFnData::kIntArray);
    enabled = number.create("enabled", "ena", MFnNumericData::kBoolean, true);
    number.setConnectable(false);
    reverseB = number.create("reverseB", "rvb", MFnNumericData::kBoolean, false);
    number.setConnectable(false);
    stiffness = number.create("stiffness", "stf", MFnNumericData::kDouble, defaults.stiffness);
    number.setMin(1e-6);
    number.setMax(1e6);
    number.setConnectable(false);
    gap = number.create("gapMm", "gap", MFnNumericData::kDouble, 0);
    number.setMin(0.0);
    number.setMax(1e6);
    number.setConnectable(false);
    auto frames = [&](const char* name, const char* key, int value, int minimum = 0) {
        auto attr = number.create(name, key, MFnNumericData::kInt, value);
        number.setMin(minimum);
        number.setMax(1000000);
        number.setConnectable(false);
        return attr;
    };
    delay = frames("delayFrames", "dlf", defaults.delayFrames);
    closeTime = frames("closeFrames", "clf", defaults.closeFrames);
    zip = frames("zipFrames", "zpf", defaults.zipFrames, -1000000);
    hold = frames("holdFrames", "hdf", defaults.holdFrames);
    for(auto attr : {clothA, clothB, ownerA, ownerB, topologyA, topologyB, verticesA, verticesB,
                     arcA, arcB, enabled, reverseB, stiffness, gap, delay, closeTime, zip, hold})
    {
        auto result = addAttribute(attr);
        if(!result) return result;
    }
    return MS::kSuccess;
}

MStatus Material::initialize()
{
    const Physics defaults;
    density = parameter("arealDensity", "adn", defaults.arealDensity * 1000);
    stretch = parameter("stretch", "str", defaults.stretch);
    shear = parameter("shear", "shr", defaults.shear);
    bending = parameter("bending", "bnd", defaults.bending);
    auto setting = [](const char* name, const char* shortName, double value, double min, double max) {
        MFnNumericAttribute number;
        auto attr = number.create(name, shortName, MFnNumericData::kDouble, value);
        number.setMin(min);
        number.setMax(max);
        number.setConnectable(false);
        return attr;
    };
    bendPlasticity = setting("bendPlasticity", "bpl", defaults.plasticity.rate, 0, 1000);
    bendYieldCurvature = setting("bendYieldCurvature", "byc", defaults.plasticity.yieldCurvature, 0, 1e6);
    bendMaxAngle = setting("bendMaxAngle", "bma", defaults.plasticity.maxAngle, 0.01, 180);
    bendFlowSeconds = setting("bendFlowSeconds", "bfs", defaults.plasticity.duration, 0, 1e6);
    for(auto attr : {density, stretch, shear, bending, bendPlasticity, bendYieldCurvature,
                     bendMaxAngle, bendFlowSeconds})
    {
        auto result = addAttribute(attr);
        if(!result) return result;
    }
    return MS::kSuccess;
}

MStatus Cloth::initialize()
{
    MFnMessageAttribute link;
    MFnTypedAttribute typed;
    MFnMatrixAttribute transform;
    solver = link.create("solver", "sol");
    input = typed.create("inMesh", "in", MFnData::kMesh);
    typed.setStorable(false);
    matrix = transform.create("inputMatrix", "imat");
    transform.setStorable(false);
    MFnNumericAttribute number;
    restFrame = number.create("restFrame", "rf", MFnNumericData::kInt, 1);
    number.setConnectable(false);
    restTopology = typed.create("restTopology", "rtp", MFnData::kString);
    typed.setHidden(true);
    noFixed = number.create("noFixed", "nfx", MFnNumericData::kBoolean, false);
    number.setConnectable(false);
    number.setHidden(true);
    fixed = typed.create("fixedVertices", "fxv", MFnData::kIntArray);
    typed.setHidden(true);
    const Physics defaults;
    selfContact = number.create("selfContact", "sct", MFnNumericData::kBoolean, true);
    number.setConnectable(false);
    MFnEnumAttribute mode;
    initialization = mode.create("initialization", "ini", 0);
    mode.addField("Standard", 0);
    mode.addField("ContactOnly", 1);
    mode.addField("SagFree", 2);
    mode.setConnectable(false);
    thickness = parameter("thicknessMm", "tmm", defaults.thickness * 1000);
    material = link.create("material", "mat");
    pairCollider = link.create("pairCollider", "pco");
    pairFriction = number.create("pairFriction", "pfr", MFnNumericData::kDouble, defaultFriction);
    number.setMin(0.);
    number.setConnectable(false);
    MFnCompoundAttribute pairs;
    contactPairs = pairs.create("contactPairs", "cps");
    pairs.setArray(true);
    pairs.setHidden(true);
    pairs.addChild(pairCollider);
    pairs.addChild(pairFriction);
    requiresMaterial = number.create("requiresMaterial", "rmat", MFnNumericData::kBoolean, false);
    number.setHidden(true);
    number.setConnectable(false);
    followStrength = influence("followStrength", "fstr");
    followWeights = storedData("followWeights", "fwt", MFnData::kDoubleArray);
    followTopology = storedData("followTopology", "ftp", MFnData::kString);
    // Preserve the embedded parameters on legacy scenes until a material is assigned.
    density = parameter("arealDensity", "adn", defaults.arealDensity * 1000, true);
    stretch = parameter("stretch", "str", defaults.stretch, true);
    shear = parameter("shear", "shr", defaults.shear, true);
    bending = parameter("bending", "bnd", defaults.bending, true);
    for(auto attr : {solver, input, matrix, restFrame, restTopology, fixed, noFixed, material, requiresMaterial,
                     followStrength, followWeights, followTopology, selfContact, initialization, contactPairs,
                     density, thickness, stretch, shear, bending})
    {
        MStatus result = addAttribute(attr);
        if(!result) return result;
    }
    return MS::kSuccess;
}

MStatus ColliderNode::initialize()
{
    MFnMessageAttribute link;
    MFnTypedAttribute typed;
    MFnMatrixAttribute transform;
    MFnNumericAttribute number;
    solver = link.create("solver", "sol");
    input = typed.create("inMesh", "in", MFnData::kMesh);
    typed.setStorable(false);
    matrix = transform.create("inputMatrix", "imat");
    transform.setStorable(false);
    radius = number.create("radiusMm", "rmm", MFnNumericData::kDouble, Collider{}.radius * 1000);
    number.setMin(1e-6);
    number.setConnectable(false);
    strength = number.create("driveStrength", "dst", MFnNumericData::kDouble, Collider{}.strength);
    number.setMin(1e-6);
    number.setConnectable(false);
    enabled = number.create("enabled", "en", MFnNumericData::kBoolean, true);
    number.setConnectable(false);
    friction = number.create("friction", "frc", MFnNumericData::kDouble, defaultFriction);
    number.setMin(0.0);
    number.setConnectable(false);
    selfContact = number.create("selfContact", "sct", MFnNumericData::kBoolean, true);
    number.setConnectable(false);
    for(auto attr : {solver, input, matrix, radius, strength, enabled, friction, selfContact})
    {
        auto result = addAttribute(attr);
        if(!result) return result;
    }
    return MS::kSuccess;
}

MStatus Cache::initialize()
{
    MFnMessageAttribute link;
    MFnTypedAttribute typed;
    MFnNumericAttribute number;
    MFnUnitAttribute unit;
    MFnMatrixAttribute transform;
    cloth = link.create("cloth", "cl");
    resultShape = link.create("resultShape", "rsh");
    input = typed.create("inMesh", "in", MFnData::kMesh);
    typed.setStorable(false);
    time = unit.create("inTime", "tm", MFnUnitAttribute::kTime, 0.0);
    unit.setStorable(false);
    inverse = transform.create("worldToLocal", "wtl");
    transform.setStorable(false);
    path = typed.create("manifestPath", "mp", MFnData::kString);
    identity = typed.create("boundClothId", "bci", MFnData::kString);
    typed.setHidden(true);
    checksum = typed.create("boundOutputHash", "boh", MFnData::kString);
    typed.setHidden(true);
    substepsHash = typed.create("boundSubstepHash", "bsh", MFnData::kString);
    typed.setHidden(true);
    group = typed.create("layerGroup", "lyg", MFnData::kString);
    typed.setHidden(true);
    enabled = number.create("enabled", "en", MFnNumericData::kBoolean, false);
    number.setChannelBox(true);
    blendSubsteps = number.create("blendSubsteps", "bsu", MFnNumericData::kBoolean, false);
    number.setHidden(true);
    number.setConnectable(false);
    output = typed.create("outMesh", "out", MFnData::kMesh);
    typed.setWritable(false);
    typed.setStorable(false);
    status = typed.create("outStatus", "ost", MFnData::kString);
    typed.setWritable(false);
    typed.setStorable(false);
    sampleFrame = number.create("outSampleFrame", "osf", MFnNumericData::kDouble, 0.);
    number.setWritable(false);
    number.setStorable(false);
    sampleRate = number.create("outSamplesPerFrame", "ospf", MFnNumericData::kInt, 0);
    number.setWritable(false);
    number.setStorable(false);
    nextFrame = number.create("outNextSampleFrame", "onsf", MFnNumericData::kDouble, 0.);
    number.setWritable(false);
    number.setStorable(false);
    sampleWeight = number.create("outSampleWeight", "osw", MFnNumericData::kDouble, 0.);
    number.setWritable(false);
    number.setStorable(false);
    for(auto attr : {cloth, resultShape, input, time, inverse, path, identity, checksum, substepsHash, group,
                     enabled, blendSubsteps, output, status, sampleFrame, sampleRate, nextFrame, sampleWeight})
    {
        MStatus result = addAttribute(attr);
        if(!result) return result;
    }
    for(auto src : {input, time, inverse, path, identity, checksum, substepsHash, group, enabled, blendSubsteps})
        for(auto dst : {output, status, sampleFrame, sampleRate, nextFrame, sampleWeight})
        {
            MStatus result = attributeAffects(src, dst);
            if(!result) return result;
        }
    return MS::kSuccess;
}

}
