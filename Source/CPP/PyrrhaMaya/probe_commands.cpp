#include "constraints.h"
#include "sample_grid.h"
#include "nodes.h"
#include "scene.h"

#include <pyrrha/layers.h>
#include <pyrrha/contact_section.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <maya/MAnimControl.h>
#include <maya/MArgList.h>
#include <maya/MComputation.h>
#include <maya/MDGContextGuard.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>

namespace pyrrha::maya
{
namespace
{
using Json = nlohmann::json;
struct Progress
{
    MComputation operation;
    Progress() { operation.beginComputation(); }
    ~Progress() { operation.endComputation(); }
    void check()
    {
        if (operation.isInterruptRequested()) throw std::runtime_error("Probe cancelled.");
    }
};

class ProbeFrames final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            if (args.length() != 2) throw std::invalid_argument("Pass a result and probe options.");
            Progress progress;
            auto value = measureLayerFrames(contactResultPath(args.asString(0)), args.asString(1).asUTF8(),
                                            [&] { progress.check(); });
            setResult(utf8(value));
            return MS::kSuccess;
        }
        catch (const std::exception& e) { return error(e); }
    }
};

struct GoalRegion
{
    Indices faces, original;
    GoalRegion(const Indices& topology, unsigned count, const Binding& goal)
    {
        std::vector<bool> active(count);
        for (auto vertex : goal.indices) active.at(vertex) = true;
        for (std::size_t i = 0; i < topology.size(); i += 3)
            if (active[topology[i]] && active[topology[i+1]] && active[topology[i+2]])
            {
                faces.insert(faces.end(), topology.begin()+i, topology.begin()+i+3);
                original.push_back(static_cast<std::uint32_t>(i/3));
            }
        if (faces.empty()) throw std::invalid_argument("Goal weights must cover a complete triangle.");
    }
};

Point3d mm(Point3d p)
{
    for (auto& x : p) x *= 1000;
    return p;
}

class ProbeTargets final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            if (args.length() != 6) throw std::invalid_argument("Expected cloth, peer, Goal, body and steps.");
            const auto nodes = network(args.asString(0));
            const auto peer = network(args.asString(1));
            if (peer.cloth == nodes.cloth) throw std::invalid_argument("Choose a different peer.");
            auto spec = settings(nodes);
            auto topology = meshIndices(inputMesh(nodes), spec.vertices);
            std::uint32_t peerVertices;
            meshIndices(inputMesh(peer), peerVertices);
            readPhysics(spec, nodes, topology, peerVertices);
            const auto colliders = readColliders(spec, nodes);
            DriveMap map;
            const auto drives = readDrives(spec, nodes, topology, map);
            const auto& p = *spec.physics;
            const std::string id = args.asString(2).asUTF8(), tool = args.asString(3).asUTF8();
            auto channel = std::find_if(p.drives.begin(), p.drives.end(), [&](const DriveChannel& c) {
                return c.kind == "goal" && c.id == id;
            });
            auto c = std::find_if(p.colliders.begin(), p.colliders.end(),
                                  [&](const Collider& item) { return item.id == tool; });
            if (channel == p.drives.end() || c == p.colliders.end())
                throw std::invalid_argument("Choose a weighted Goal and an active collider.");
            const auto& goal = drives.at(channel-p.drives.begin());
            const auto& body = colliders.at(c-p.colliders.begin());
            const GoalRegion region(topology, spec.vertices, goal);
            MStatus status;
            const auto first = args.asInt(4, &status);
            check(status, "Invalid first step");
            const auto last = args.asInt(5, &status);
            check(status, "Invalid last step");
            if (first < 0 || last < first || last >= spec.stepSamples() || last-first >= 4096)
                throw std::invalid_argument("Invalid target sampling window.");
            Progress progress;
            auto now = MAnimControl::currentTime();
            auto timeAt = [&](int step) {
                return MTime(gridFrame(spec.start, step, p.substeps), MTime::uiUnit());
            };
            if (now != timeAt(first))
            {
                // Refresh the timed evaluation after the user edits a key.
                MDGContextGuard guard{MDGContext(timeAt(first > 0 ? first-1 : 1))};
                MPlug(goal.node, Constraint::targetMesh).asMObject();
                MPlug(goal.node, Constraint::target).asMObject();
                MPlug(goal.node, Constraint::strength).asDouble();
                MPlug(body.node, ColliderNode::input).asMObject();
                MPlug(body.node, ColliderNode::matrix).asMObject();
            }
            std::unique_ptr<IndexedSurface> cloth, proxy;
            auto rows = Json::array();
            for (int step = first; step <= last; ++step)
            {
                progress.check();
                const auto time = timeAt(step);
                MDGContextGuard guard{time == now ? MDGContext::fsNormal : MDGContext(time)};
                const auto target = goalPositions(goal, topology, spec.vertices);
                const auto collider = sampleCollider(body.node, *c, body.topology);
                const SurfaceView a{target, region.faces}, b{collider, body.topology};
                if (!cloth)
                {
                    cloth = std::make_unique<IndexedSurface>(a);
                    proxy = std::make_unique<IndexedSurface>(b);
                }
                else
                {
                    cloth->refit(target);
                    proxy->refit(collider);
                }
                const auto gap = cloth->distanceTo(*proxy);
                const auto points = closestPoints(a, gap.firstFace, b, gap.secondFace);
                rows.push_back({{"step", step}, {"strength", driveStrength(goal)},
                                {"gapMm", 1000*gap.distance}, {"clothFace", region.original.at(gap.firstFace)},
                                {"bodyFace", gap.secondFace}, {"clothMm", mm(points.first)},
                                {"bodyMm", mm(points.second)}});
            }
            Json report = {{"clothId", spec.clothId}, {"colliderId", tool}, {"goalId", id},
                           {"faces", region.original.size()}, {"start", spec.start},
                           {"substeps", p.substeps}, {"requiredMm", 1000*(.5*p.thickness + c->radius)},
                           {"rows", std::move(rows)}};
            setResult(utf8(report.dump()));
            return MS::kSuccess;
        }
        catch (const std::exception& e) { return error(e); }
    }
};
}

void* probeFramesCommand() { return new ProbeFrames; }
void* probeTargetsCommand() { return new ProbeTargets; }
}
