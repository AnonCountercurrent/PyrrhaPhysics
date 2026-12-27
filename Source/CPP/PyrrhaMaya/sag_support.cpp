#include "constraints.h"
#include "nodes.h"
#include "scene.h"

#include <pyrrha/drives.h>
#include <pyrrha/resolution.h>
#include <pyrrha/sag_support.h>
#include <nlohmann/json.hpp>

#include <maya/MAnimControl.h>
#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFnDagNode.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>

#include <numeric>

namespace pyrrha::maya
{
namespace
{
using Json = nlohmann::json;

struct Snapshot
{
    Job job;
    Network n;
    Positions x;
    std::vector<ContactMesh> colliders;
    std::vector<Positions> targets;
    DriveField goals;

    Snapshot(const MString& name, bool components)
    {
        n = network(name);
        auto& s = job.spec;
        s = settings(n);
        job.triangles = meshIndices(inputMesh(n),s.vertices);
        readPhysics(s,n,job.triangles);
        colliders = readColliders(s,n);
        auto bindings = readDrives(s,n,job.triangles,job.driveMap);
        s.validate();

        // Flush Maya 2022's secondary context after edits to animation keys.
        // Never change the visible time or the user's active undo chunk.
        const auto now = MAnimControl::currentTime();
        const MTime start(s.start,MTime::uiUnit());
        if(now != start)
        {
            const auto other = s.end > s.start ? MTime(s.start+1,MTime::uiUnit()) : now;
            MDGContextGuard warm{MDGContext(other)};
            MPlug(n.cloth,Cloth::input).asMObject();
            MPlug(n.cloth,Cloth::matrix).asMObject();
            for(const auto& body : colliders)
            {
                MPlug(body.node,ColliderNode::input).asMObject();
                MPlug(body.node,ColliderNode::matrix).asMObject();
            }
            for(const auto& b : bindings)
            {
                MPlug(b.node,b.strength).asDouble();
                if(!b.target.isNull()) MPlug(b.node,Constraint::target).asMObject();
                if(!b.mesh.isNull()) MPlug(b.node,Constraint::targetMesh).asMObject();
            }
        }
        MDGContextGuard frame{now == start ? MDGContext::fsNormal : MDGContext(start)};
        auto data = inputMesh(n);
        std::uint32_t count;
        if(meshIndices(data,count) != job.triangles || count != s.vertices)
            throw std::runtime_error("Triangle indices changed at start. Use a fixed topology.");
        if(components && (meshIndices(plug(n.result,"outMesh").asMObject(),count) != job.triangles
                           || count != s.vertices))
            throw std::runtime_error("Displayed face indices differ from input at the start frame.");
        x = worldPoints(data,worldMatrix(MPlug(n.cloth,Cloth::matrix)));
        auto& p = *s.physics;
        validateRest(x,job.triangles,p.thickness,p.selfContact);
        for(std::size_t b = 0; b < colliders.size(); ++b)
        {
            const auto& body = colliders[b];
            targets.push_back(sampleCollider(body.node,p.colliders.at(b),body.topology));
        }
        if(!bindings.empty())
        {
            goals.resize(s.vertices);
            accumulateGoals(job,sampleDrives(bindings,x,job.triangles,s.vertices),goals);
            for(auto id : p.fixed) goals.at(id) = Goal{};
        }
    }
};

Json measure(const Snapshot& pose, bool components)
{
    const auto& s = pose.job.spec;
    const auto& n = pose.n;
    const auto& p = *s.physics;
    const auto& t = pose.job.triangles;
    const double radius = p.thickness/2;
    const SupportSheet sheet{{pose.x,t},p.fixed,radius,p.arealDensity/p.thickness,p.gravityY};
    Json report = {{"cloth",MFnDependencyNode(n.cloth).name().asUTF8()},
                   {"clothId",s.clothId},{"vertices",s.vertices},{"start",s.start},{"fps",s.fps},
                   {"topologyHash",topologyHash(s.vertices,t)},{"activationMm",activationDistance*1000},
                   {"result",MFnDagNode(n.result).fullPathName().asUTF8()},
                   {"source",MFnDagNode(n.input).fullPathName().asUTF8()},
                   {"gravityY",p.gravityY},{"pins",p.fixed.size()},{"drives",p.drives.size()},
                   {"bodies",Json::array()}};
    auto& rows = report["bodies"];
    std::vector<SupportBody> surfaces;
    bool clear = true;
    if(!pose.colliders.empty() || p.selfContact)
    {
        IndexedSurface cloth(sheet.surface);
        if(p.selfContact)
        {
            const auto self = cloth.selfClearance(p.thickness,activationDistance);
            clear &= self.conflicts == 0;
            auto& item = report["self"];
            item = {{"thicknessMm",1000*self.thickness},{"rangeMm",1000*self.range},
                    {"pairs",self.pairs},{"conflicts",self.conflicts}};
            if(self.pairs)
            {
                item["firstFace"] = self.closest.firstFace;
                item["secondFace"] = self.closest.secondFace;
                item["gapMm"] = 1000*self.closest.distance;
                item["marginMm"] = 1000*(self.closest.distance - self.thickness);
            }
        }
        for(std::size_t b = 0; b < pose.colliders.size(); ++b)
        {
            const auto& c = p.colliders[b];
            const auto& body = pose.colliders[b];
            surfaces.push_back({{pose.targets[b],body.topology},c.radius});
            auto gap = initialContact(cloth,IndexedSurface(surfaces.back().surface),radius,c.radius);
            clear &= gap.clear();
            rows.push_back({{"colliderId",c.id},{"collider",MFnDependencyNode(body.node).name().asUTF8()},
                            {"source",MFnDagNode(body.input).fullPathName().asUTF8()},
                            {"topologyHash",c.topologyHash},{"clothFace",gap.closest.firstFace},
                            {"colliderFace",gap.closest.secondFace},{"gapMm",1000*gap.closest.distance},
                            {"requiredMm",1000*gap.required},{"clear",gap.clear()},
                            {"marginMm",1000*(gap.closest.distance-gap.required)}});
        }
    }
    report["clear"] = clear;
    if(!clear) return report;
    auto support = inspectSupport(sheet,surfaces,pose.goals);
    const auto mass = std::accumulate(support.mass.begin(),support.mass.end(),0.0);
    report["massKg"] = mass;
    report["gravityForceY"] = mass*p.gravityY;
    report["parts"] = support.parts.size();
    std::size_t bad = 0;
    double pinY = 0;
    for(const auto& part : support.parts)
    {
        pinY += part.fixedReaction[1];
        if(!part.balanced && bad++ == 0)
            report["firstUnsupported"] = {{"vertex",part.first},{"vertices",part.vertices},
                                          {"candidates",part.candidates},{"pins",part.pins}};
    }
    report["unsupported"] = bad;
    if(!bad) report["fixedReactionY"] = pinY;
    std::vector<double> reactionY(rows.size());
    std::vector<Indices> candidates(rows.size());
    for(const auto& c : support.normals)
    {
        candidates.at(c.body).push_back(c.vertex);
        reactionY[c.body] += c.pressure*c.normal[1];
    }
    for(std::size_t i = 0; i < rows.size(); ++i)
    {
        rows[i]["candidates"] = candidates[i].size();
        if(!bad) rows[i]["reactionY"] = reactionY[i];
        if(components) rows[i]["candidateVertices"] = candidates[i];
    }
    if(components && bad)
    {
        Indices ids;
        for(std::uint32_t i = 0; i < support.partAt.size(); ++i)
            if(!support.parts[support.partAt[i]].balanced) ids.push_back(i);
        report["unsupportedVertices"] = ids;
    }
    return report;
}

class InspectSupport final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(),args,&status);
            check(status,"Read support check flags");
            bool ids = flags.isFlagSet("-vi");
            setResult(utf8(measure(Snapshot(clothArgument(flags),ids),ids).dump()));
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};
}

void* inspectSupportCommand() { return new InspectSupport; }

MSyntax inspectSupportSyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-vi","-vertexIds");
    return syntax;
}
}
