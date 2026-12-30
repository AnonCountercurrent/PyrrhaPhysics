#include "constraints.h"
#include "collider_start.h"
#include "nodes.h"
#include "scene.h"

#include <pyrrha/layers.h>
#include <pyrrha/resolution.h>
#include <nlohmann/json.hpp>

#include <maya/MArgList.h>
#include <maya/MAnimControl.h>
#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFnDagNode.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>

namespace pyrrha::maya
{
namespace
{
using Json = nlohmann::json;

// Maya 2022 can keep an edited key's old matrix in a reused timed context.
// Move the input plugs through a second time first, without moving Maya's
// timeline (which can mark a saved scene modified).
void refreshInput(MObject node, MObject mesh, MObject matrix)
{
    MPlug(node, mesh).asMObject();
    MPlug(node, matrix).asMObject();
}

struct Garment
{
    Job job;
    Network nodes;
    Positions points;
    std::vector<MObject> colliders;
    Json info;

    explicit Garment(const MString& name)
    {
        if (!name.length()) throw std::invalid_argument("Choose two garments.");
        nodes = network(name);
        auto& s = job.spec;
        s = settings(nodes);
        s.jobId = s.clothId;
        job.triangles = meshIndices(inputMesh(nodes), s.vertices);
    }

    void readSettings(std::uint32_t peerVertices)
    {
        auto& s = job.spec;
        readPhysics(s, nodes, job.triangles, peerVertices);
        for (auto& c : readColliders(s, nodes))
        {
            colliders.push_back(c.node);
            job.colliderTriangles.push_back(std::move(c.topology));
        }
        readDrives(s, nodes, job.triangles, job.driveMap);
        s.validate();
        const auto& p = *s.physics;
        info = {{"clothId", s.clothId},
                {"material", {{"arealDensity", p.arealDensity}, {"thickness", p.thickness},
                              {"stretch", p.stretch}, {"shear", p.shear}, {"bending", p.bending}}},
                {"cloth", MFnDependencyNode(nodes.cloth).name().asUTF8()},
                {"vertices", s.vertices},
                {"triangles", job.triangles.size() / 3},
                {"topologyHash", topologyHash(s.vertices, job.triangles)},
                {"source", MFnDagNode(nodes.input).fullPathName().asUTF8()},
                {"result", MFnDagNode(nodes.result).fullPathName().asUTF8()},
                {"start", s.start},
                {"end", s.end},
                {"fps", s.fps}};
    }

    void sample()
    {
        const auto& s = job.spec;
        auto mesh = inputMesh(nodes);
        std::uint32_t vertices = 0;
        if (meshIndices(mesh, vertices) != job.triangles || vertices != s.vertices)
            throw std::runtime_error("Triangle indices changed at start. Use a fixed topology.");
        points = worldPoints(mesh, worldMatrix(MPlug(nodes.cloth, Cloth::matrix)));
        inspectResolution(points, job.triangles, s.physics->thickness).requireClear();
    }
};

Json corners(const Indices& triangles, std::size_t face)
{
    return Json::array({triangles.at(3 * face), triangles.at(3 * face + 1), triangles.at(3 * face + 2)});
}

Json contacts(const LayerStart& start, const Garment& a, const Garment& b)
{
    Json rows = Json::array();
    for (std::size_t i = 0; i < start.contacts.size(); ++i)
    {
        const auto& c = a.job.spec.physics->colliders[i];
        const auto& node = a.colliders.at(i);
        const auto shape = MPlug(node, ColliderNode::input).source().node();
        for (unsigned j = 0; j < 2; ++j)
        {
            const auto& measure = start.contacts[i][j];
            const auto& gap = measure.closest;
            rows.push_back({{"member", j},
                            {"colliderId", c.id},
                            {"collider", MFnDependencyNode(node).name().asUTF8()},
                            {"source", MFnDagNode(shape).fullPathName().asUTF8()},
                            {"radiusMm", 1000 * c.radius},
                            {"friction", (j ? b : a).job.spec.physics->colliders[i].friction},
                            {"clothFace", gap.firstFace},
                            {"colliderFace", gap.secondFace},
                            {"clothCorners", corners((j ? b : a).job.triangles, gap.firstFace)},
                            {"colliderCorners", corners(a.job.colliderTriangles[i], gap.secondFace)},
                            {"topologyHash", c.topologyHash},
                            {"gapMm", 1000 * gap.distance},
                            {"requiredMm", 1000 * measure.required},
                            {"marginMm", 1000 * (gap.distance - measure.required)},
                            {"clear", measure.clear()}});
        }
    }
    return rows;
}

class Inspect final : public MPxCommand
{
  public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Pass two cloth nodes.");
            MString first, second;
            check(flags.getCommandArgument(0, first), "Read first garment");
            check(flags.getCommandArgument(1, second), "Read second garment");
            Garment a(first), b(second);
            a.readSettings(b.job.spec.vertices);
            b.readSettings(a.job.spec.vertices);
            std::vector<Positions> targets;
            const auto& spec = a.job.spec;
            const MTime frame(spec.start, MTime::uiUnit());
            const MTime now = MAnimControl::currentTime();
            if (now != frame)
            {
                const auto other = spec.end > spec.start ? MTime(spec.start + 1, MTime::uiUnit()) : now;
                MDGContextGuard guard{MDGContext(other)};
                for (const auto& garment : {a.nodes.cloth, b.nodes.cloth})
                    refreshInput(garment, Cloth::input, Cloth::matrix);
                for (const auto& node : a.colliders)
                    refreshInput(node, ColliderNode::input, ColliderNode::matrix);
            }
            {
                MDGContextGuard guard{now == frame ? MDGContext::fsNormal : MDGContext(frame)};
                a.sample();
                b.sample();
                for (std::size_t i = 0; i < a.colliders.size(); ++i)
                    targets.push_back(sampleCollider(a.colliders[i], a.job.spec.physics->colliders[i],
                                                     a.job.colliderTriangles[i]));
            }
            const auto start = inspectLayerStart(a.job, a.points, b.job, b.points, targets);
            auto& p = *a.job.spec.physics;
            Json report = {
                {"members", Json::array({a.info, b.info})},
                {"gapMm", 1000 * start.layers.closest.distance},
                {"requiredMm", 500 * (p.thickness + b.job.spec.physics->thickness)},
                {"firstFace", start.layers.closest.firstFace},
                {"secondFace", start.layers.closest.secondFace},
                {"layersClear", start.layers.clear()},
                {"layerLimitMm", 1000 * start.layers.required},
                {"layerPrecisionMm", 1000 * (start.layers.required - .5 * (p.thickness + b.job.spec.physics->thickness))},
                {"layerMarginMm", 1000 * (start.layers.closest.distance - start.layers.required)},
                {"contacts", contacts(start, a, b)},
                {"fabricFriction", defaultFriction},
                {"velocityTolerance", p.convergence()},
                {"clear", start.clear()},
                {"substeps", p.substeps},
                {"colliders", p.colliders.size()},
                {"preconditioner", p.preconditioner == Preconditioner::mas ? "mas" : "diagonal"}};
            Json checks = Json::array();
            for (std::size_t i = 0; i < a.colliders.size(); ++i)
                checks.push_back(colliderStartRow(a.colliders[i], p.colliders[i],
                                                  a.job.colliderTriangles[i], start.colliderSelf.at(i)));
            report["colliderSelf"] = std::move(checks);
            if(p.velocityPrediction) report["velocityPrediction"] = true;
            setResult(utf8(report.dump()));
            return MS::kSuccess;
        }
        catch (const std::exception& e)
        {
            return error(e);
        }
    }
};
}
void* inspectLayersCommand()
{
    return new Inspect;
}
MSyntax inspectLayersSyntax()
{
    MSyntax s;
    s.addArg(MSyntax::kString);
    s.addArg(MSyntax::kString);
    return s;
}
}
