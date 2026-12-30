#include "display_mesh.h"
#include "display_playback.h"
#include "sample_grid.h"
#include "shape_hold.h"
#include "wrap_node.h"
#include "mesh_utils.h"
#include "nodes.h"
#include "mounted.h"
#include "scene.h"

#include <pyrrha/display_check.h>
#include <pyrrha/digest.h>
#include <pyrrha/contact_section.h>
#include <nlohmann/json.hpp>

#include <maya/MAnimControl.h>
#include <maya/MArgList.h>
#include <maya/MComputation.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnDoubleArrayData.h>
#include <maya/MPxCommand.h>
#include <maya/MPoint.h>

#include <algorithm>
#include <map>
#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MDoubleArray.h>

namespace pyrrha::maya
{
namespace
{
using W = WrapNode;
using Json = nlohmann::json;
using Mesh = DisplayMesh;

struct Progress
{
    MComputation job;
    Progress() { job.beginComputation(); }
    ~Progress() { job.endComputation(); }
    void check()
    {
        if(job.isInterruptRequested()) throw std::runtime_error("Display inspection cancelled.");
    }
};

MObject object(const std::string& name)
{
    if(name.empty()) return MObject::kNullObj;
    return named(utf8(name));
}

MObject meshObject(const std::string& name)
{
    auto shape = object(name);
    if(!shape.hasFn(MFn::kMesh) || MFnDagNode(shape).isInstanced(true))
        throw std::invalid_argument("Specify a unique mesh shape for display inspection.");
    return shape;
}

struct Sample
{
    Mesh mesh;
    std::string topology, key;

    Sample(const MPlug& data, const MPlug& transform)
    {
        const auto matrix = worldMatrix(transform);
        auto geometry = data.asMObject();
        if(geometry.isNull()) throw std::runtime_error("Missing display geometry.");
        mesh = triangulate(geometry,matrix);
        // Polygon identity is stable even when Maya changes a quad diagonal.
        MStatus status;
        MFnMesh fn(geometry,&status);
        check(status,"Read display polygons");
        MIntArray counts, indices;
        check(fn.getVertices(counts,indices),"Read display connectivity");
        Indices sizes(counts.length()), corners(indices.length());
        for(unsigned i=0; i<counts.length(); ++i) sizes[i] = counts[i];
        for(unsigned i=0; i<indices.length(); ++i) corners[i] = indices[i];
        topology = wrapTopology({mesh.xyz,sizes,corners});
        Digest digest;
        digest.update(topology.data(),topology.size());
        digest.update(mesh.indices.data(),mesh.indices.size()*sizeof(mesh.indices[0]));
        digest.update(mesh.xyz.data(),mesh.xyz.size()*sizeof(mesh.xyz[0]));
        key = digest.finish();
    }
    explicit Sample(const MObject& shape)
        : Sample(plug(shape,"outMesh"),plug(shape,"worldMatrix").elementByLogicalIndex(0)) {}
};

// A display selection belongs to the ordered polygons, not a particular quad
// diagonal. Resolve the triangle mask again on every sampled tessellation.
struct Region
{
    std::string topology, key;
    bool byFace = false;
    Indices indices;

    void read(const Json& region, const MObject& shape)
    {
        if(region.at("identity")!=identity(shape))
            throw std::invalid_argument("The selected display mesh was replaced.");
        topology = region.at("topology").get<std::string>();
        if(topology.size()!=64 || (region.at("kind")!="faces" && region.at("kind")!="vertices"))
            throw std::invalid_argument("Invalid display selection.");
        byFace = region.at("kind")=="faces";
        const auto& ids = region.at("ids");
        if(!ids.is_array() || ids.empty() || ids.size()>30000000)
            throw std::invalid_argument("Select display vertices or faces.");
        for(const auto& id : ids)
        {
            if(!id.is_number_unsigned() || id.get<std::uint64_t>()>=30000000 ||
               (!indices.empty() && id.get<std::uint32_t>()<=indices.back()))
                throw std::invalid_argument("Invalid or repeated display component.");
            indices.push_back(id.get<std::uint32_t>());
        }
        Digest digest;
        digest.update(&byFace,sizeof(byFace));
        digest.update(indices.data(),sizeof(indices[0])*indices.size());
        key = digest.finish();
    }

    bool active() const { return !indices.empty(); }

    DisplayFaces masks(const Sample& sample, std::vector<bool>& points) const
    {
        if(!active()) return {};
        const auto& m = sample.mesh;
        if(topology!=sample.topology || m.polygons.empty())
            throw std::invalid_argument("Display selection topology changed.");
        if(indices.back()>=(byFace ? m.polygons.back()+1ull : m.xyz.size()/3))
            throw std::invalid_argument("Display component out of range.");
        points.assign(m.xyz.size()/3,false);
        DisplayFaces polygons, faces(m.polygons.size());
        if(byFace) polygons.resize(m.polygons.back()+1ull);
        for(auto i : indices) (byFace ? polygons : points)[i] = true;
        for(std::size_t f=0; f<m.polygons.size(); ++f)
        {
            if(byFace)
            {
                if(!polygons[m.polygons[f]]) continue;
                faces[f] = true;
                for(unsigned k=0; k<3; ++k) points.at(m.indices[3*f+k]) = true;
            }
            else
                for(unsigned k=0; k<3; ++k)
                    if(points.at(m.indices[3*f+k])) { faces[f] = true; break; }
        }
        return faces;
    }
};

Positions relative(const Positions& xyz, const MMatrix& inverse)
{
    Positions result(xyz.size());
    for(std::size_t i=0; i<xyz.size(); i+=3)
    {
        const auto p = MPoint(100.*xyz[i],100.*xyz[i+1],100.*xyz[i+2])*inverse;
        for(unsigned j=0; j<3; ++j) result[i+j] = static_cast<float>(p[j]*.01);
    }
    return result;
}

Positions subtract(const Positions& x, const Positions& y)
{
    if(x.size()!=y.size()) throw std::runtime_error("Display vertex count changed.");
    Positions r(x.size());
    for(std::size_t i=0; i<x.size(); ++i) r[i]=x[i]-y[i];
    return r;
}

Json peak(const Positions& dif, const std::vector<bool>& points, const std::vector<double>* weights=nullptr)
{
    double best = -1;
    std::size_t index = 0, count = 0;
    for(std::size_t i=0; i<dif.size(); i+=3)
    {
        if(!points.empty() && !points.at(i/3)) continue;
        if(weights && weights->at(i/3)!=0) continue;
        ++count;
        double d = 0;
        for(unsigned k=0; k<3; ++k) d += double(dif[i+k])*dif[i+k];
        if(!std::isfinite(d)) throw std::runtime_error("Non-finite display measurement.");
        if(d > best) { best = d; index = i; }
    }
    if(!count) return nullptr;
    return {{"mm",1000*std::sqrt(best)},{"vertex",index/3},{"count",count},
            {"xyzMm",{1000.*dif[index],1000.*dif[index+1],1000.*dif[index+2]}}};
}

Json contact(const DisplayCounts& c, const Mesh& mesh, const Mesh& body)
{
    const auto& d = c.closest;
    auto pair = closestPoints(mesh.view(),d.firstFace,body.view(),d.secondFace);
    for(auto& x : pair.first) x *= 1000;
    for(auto& x : pair.second) x *= 1000;
    return {{"mm",1000*d.distance},{"face",mesh.polygons.at(d.firstFace)},
            {"triangle",d.firstFace},{"obstacleFace",body.polygons.at(d.secondFace)},
            {"obstacleTriangle",d.secondFace},{"pointMm",pair.first},{"otherMm",pair.second},
            {"touching",c.touching},{"touchingPairs",c.touchingPairs},
            {"near",c.nearFaces},{"nearPairs",c.nearPairs}};
}

// Store two first differences rather than retaining the entire shot. The
// second difference belongs to the middle sample, not the latest one.
struct Track
{
    Positions last, velocity;
    void advance(Positions current, Json& row, Json* center,
                 const char* speed, const char* jump, const std::vector<bool>& points)
    {
        if(!last.empty())
        {
            auto v = subtract(current,last);
            row[speed] = peak(v,points);
            if(!velocity.empty() && center) (*center)[jump] = peak(subtract(v,velocity),points);
            velocity = std::move(v);
        }
        last = std::move(current);
    }
};

struct History
{
    std::string topology;
    Positions start;
    Indices triangles;
    Track mesh, added;
};

struct Scan
{
    Progress progress;
    MObject finalShape, wrap, reference;
    std::vector<MObject> obstacles;
    std::vector<DisplayPlayback> playback;
    std::vector<std::string> topology;
    std::map<std::string,History> history;
    std::vector<double> weights;
    WrapBinding binding;
    Region region;
    DisplayInspector inspector;
    bool self;
    double gap;
    Json rows = Json::array();

    explicit Scan(const Json& spec)
    {
        finalShape = meshObject(spec.at("shape").get<std::string>());
        playback.emplace_back(finalShape,-1);
        if(spec.contains("region")) region.read(spec.at("region"),finalShape);
        wrap = object(spec.value("wrap",""));
        reference = object(spec.value("reference",""));
        self = spec.value("self",false);
        gap = spec.value("gapMm",1.)*.001;
        auto objects = spec.at("obstacles").get<std::vector<std::string>>();
        if(objects.size()>32) throw std::invalid_argument("Select at most 32 comparison surfaces.");
        for(const auto& name : objects)
        {
            auto body = meshObject(name);
            if(body==finalShape || std::find(obstacles.begin(),obstacles.end(),body)!=obstacles.end())
                throw std::invalid_argument("Select distinct comparison surfaces.");
            playback.emplace_back(body,static_cast<int>(obstacles.size()));
            obstacles.push_back(body);
        }
        if(wrap.isNull()) return;
        if(MFnDependencyNode(wrap).typeId()!=W::id)
            throw std::invalid_argument("Select the wrap used by the displayed mesh.");
        binding = readWrapBinding(MPlug(wrap,W::records).asMObject(),MPlug(wrap,W::checksum).asString(),
                                  MPlug(wrap,W::sourceTopology).asString(),MPlug(wrap,W::targetTopology).asString());
        MStatus status;
        auto values = MPlug(wrap,W::weights).asMObject();
        MFnDoubleArrayData array(values,&status);
        check(status,"Read display weight array");
        auto data = array.array(&status);
        check(status,"Read display weights");
        if(data.length()!=binding.points.size()) throw std::runtime_error("Incorrect display weight count.");
        weights.resize(data.length());
        check(data.get(weights.data()),"Read display weights");
    }

    Positions anchors(const Mesh& input, const Mesh& sim, double envelope) const
    {
        Positions points = input.xyz;
        for(std::size_t i = 0; i < weights.size(); ++i)
        {
            const auto& support = binding.points[i].support;
            for(unsigned j = 0; j < 3; ++j)
            {
                double x = 0;
                for(unsigned k = 0; k < 3; ++k)
                    x += support.barycentric[k]*sim.xyz.at(3*sim.indices.at(3*support.face+k)+j);
                auto& p = points.at(3*i+j);
                p = static_cast<float>(p+envelope*weights[i]*(x-p));
            }
        }
        return points;
    }

    void frame(double time)
    {
        progress.check();
        Json row{{"frame",time}};
        for(const auto& source : playback) source.describe(row);
        const auto inverse = rigidMatrix(reference).inverse();
        Digest signature;
        for(unsigned i=0; i<4; ++i) signature.update(inverse[i],4*sizeof(double));
        std::vector<Mesh> bodies;
        std::vector<SurfaceView> views;
        for(std::size_t i=0; i<obstacles.size(); ++i)
        {
            Sample body(obstacles[i]);
            if(rows.empty()) topology.push_back(body.topology);
            if(topology[i]!=body.topology) throw std::runtime_error("Comparison mesh topology changed.");
            bodies.emplace_back(std::move(body.mesh));
            signature.update(body.key.data(),body.key.size());
        }
        for(auto& body : bodies) views.push_back(body.view());
        inspector.beginSample(views, [&] { progress.check(); });

        auto held = destination(plug(finalShape,"message"),ShapeHold::id,ShapeHold::resultShape);
        if(!held.isNull()) row["holdState"] = MPlug(held,ShapeHold::status).asString().asUTF8();
        if(region.active()) signature.update(region.key.data(),region.key.size());
        std::vector<bool> points;
        std::map<std::string,DisplayCheck> tests;
        auto stage = [&](const std::string& label, const Sample& sample, const Positions* base=nullptr) {
            auto& h = history[label];
            const auto& m = sample.mesh;
            if(h.topology.empty()) h.topology = sample.topology;
            if(h.topology!=sample.topology) throw std::runtime_error("Display connectivity changed at "+label);
            auto& output = row["stages"][label];
            output = {{"triangles",m.polygons.size()},{"vertices",m.xyz.size()/3},
                      {"changedDiagonal",!h.triangles.empty() && h.triangles!=m.indices},
                      {"roundingMm",1000*m.rounding}};
            auto selected = region.masks(sample,points);
            if(region.active())
            {
                output["totalVertices"] = m.xyz.size()/3;
                output["totalTriangles"] = m.polygons.size();
                output["vertices"] = std::count(points.begin(),points.end(),true);
                output["triangles"] = std::count(selected.begin(),selected.end(),true);
            }
            h.triangles = m.indices;
            signature.update(sample.key.data(),sample.key.size());
            // Identical raw, corrected and final surfaces in *this frame* can
            // share a contact query. Each keeps its own motion and lock checks.
            auto result = tests.try_emplace(sample.key);
            auto& test = result.first->second;
            if(result.second) test = inspector.inspect(m.view(),gap,self,[&] { progress.check(); },selected);
            if(!bodies.empty())
            {
                auto nearest = contact(test.all,m,bodies.at(test.obstacle));
                nearest["obstacle"] = test.obstacle;
                output["nearest"] = std::move(nearest);
                for(std::size_t i=0; i<bodies.size(); ++i)
                    output["objects"].push_back(contact(test.objects[i],m,bodies[i]));
            }
            if(self)
            {
                output["selfFaces"] = test.selfFaces;
                output["selfPairs"] = test.selfPairs;
                if(test.selfPairs)
                    output["selfPair"] = {m.polygons[test.self.firstFace],m.polygons[test.self.secondFace]};
            }

            auto xyz = relative(m.xyz,inverse);
            if(h.start.empty()) h.start = xyz;
            const auto deform = displayDeformation({xyz,m.indices},h.start,selected,
                                                   h.mesh.last.empty() ? nullptr : &h.mesh.last);
            output["stretch"] = deform.maxStretch;
            output["stretchFace"] = m.polygons.at(deform.stretchFace);
            if(!h.mesh.last.empty())
            {
                output["turns"] = deform.turns;
                if(deform.turns) output["turnFace"] = m.polygons.at(deform.firstTurn);
            }
            auto center = rows.empty() ? nullptr : &rows.back()["stages"][label];
            if(base)
            {
                auto change = subtract(xyz,relative(*base,inverse));
                output["offset"] = peak(change,points);
                h.added.advance(std::move(change),output,center,"offsetSpeed","added",points);
            }
            h.mesh.advance(std::move(xyz),output,center,"speed","jump",points);
        };

        if(wrap.isNull())
            stage("final",Sample(finalShape));
        else
        {
            const auto status = MPlug(wrap,W::status).asString();
            if(status!="wrap" && status!="adjusted")
                throw std::runtime_error(std::string("No evaluated wrap. ")+status.asUTF8());
            row["correction"] = MPlug(wrap,W::contactState).asString().asUTF8();
            Sample input(MPlug(wrap,W::input),MPlug(wrap,W::matrix));
            Sample driver(MPlug(wrap,W::driver),MPlug(wrap,W::driverMatrix));
            Sample raw(MPlug(wrap,W::rawOutput),MPlug(wrap,W::matrix));
            Sample corrected(MPlug(wrap,W::output),MPlug(wrap,W::matrix));
            Sample result(finalShape);
            if(binding.targetTopology!=input.topology || input.topology!=result.topology ||
               input.topology!=raw.topology || input.topology!=corrected.topology)
                throw std::invalid_argument("Choose a final surface with the original wrap connectivity.");
            const auto envelope = MPlug(wrap,W::envelope).asDouble();
            signature.update(&envelope,sizeof(envelope));
            signature.update(weights.data(),weights.size()*sizeof(double));
            const std::string bindingId = MPlug(wrap,W::checksum).asString().asUTF8();
            signature.update(bindingId.data(),bindingId.size());
            auto aligned = anchors(input.mesh,driver.mesh,envelope);
            stage("input",input);
            // Simulation vertices do not share display indices. Still include
            // their geometry in the fingerprint of the material anchors.
            if(region.active()) signature.update(driver.key.data(),driver.key.size());
            else stage("sim",driver);
            stage("raw",raw,&aligned);
            stage("corrected",corrected,&raw.mesh.xyz);
            stage("final",result,&corrected.mesh.xyz);
            for(const auto& item : {std::make_pair("raw",&raw),std::make_pair("corrected",&corrected),
                                    std::make_pair("final",&result)})
                row["stages"][item.first]["locked"] = peak(subtract(item.second->mesh.xyz,input.mesh.xyz),points,
                                                             envelope==0 ? nullptr : &weights);
        }
        row["sampleKey"] = signature.finish();
        row["surfaceChecks"] = tests.size();
        rows.push_back(std::move(row));
    }

    Json run(const Json& spec)
    {
        const auto first = spec.at("first").get<double>();
        const int count = spec.at("count").get<int>();
        const int subdivisions = spec.at("subdivisions").get<int>();
        const int firstIndex = spec.value("firstIndex", 0);
        if(!std::isfinite(first) || std::abs(first)>1e7 || count<1 || count>4096 ||
           subdivisions<1 || subdivisions>128 || firstIndex<0 || firstIndex>4096-count)
            throw std::invalid_argument("Invalid display inspection range.");
        // Rechecking a range must use the original origin, not a rounded
        // Maya time from a previous sample.
        auto at = [&](int i) { return MTime(gridFrame(first, firstIndex+i, subdivisions), MTime::uiUnit()); };
        const auto now = MAnimControl::currentTime();
        // Maya 2022 can reuse a previously evaluated timed context on a second
        // read at the same time. Start with a distinct context before replaying.
        if(at(0)!=now)
        {
            MDGContextGuard refresh{MDGContext(at(count>1 ? 1 : -1))};
            plug(finalShape,"outMesh").asMObject();
            if(!wrap.isNull()) MPlug(wrap,W::output).asMObject();
            for(auto shape : obstacles) plug(shape,"outMesh").asMObject();
            if(!reference.isNull()) plug(reference,"worldMatrix").elementByLogicalIndex(0).asMObject();
        }
        for(int i=0; i<count; ++i)
        {
            const auto when = at(i);
            MDGContextGuard context{when==now ? MDGContext::fsNormal : MDGContext(when)};
            try { frame(when.value()); }
            catch(const std::exception& e)
            {
                throw std::runtime_error("Display frame "+std::to_string(when.value())+": "+e.what());
            }
        }
        Json result{{"schemaVersion",region.active()?2:1},{"rows",std::move(rows)},{"obstacleTopology",topology}};
        for(const auto& item : history) result["topology"][item.first] = item.second.topology;
        return result;
    }
};

class DisplayCommand final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            if(args.length()!=1) throw std::invalid_argument("Expected display check settings.");
            const auto spec = Json::parse(args.asString(0).asUTF8());
            if(spec.value("regionSource",false))
            {
                const auto shape = meshObject(spec.at("shape").get<std::string>());
                const Sample sample(shape);
                Json source{{"identity",identity(shape)},{"topology",sample.topology},
                            {"vertices",sample.mesh.xyz.size()/3},{"faces",sample.mesh.polygons.size()}};
                setResult(utf8(source.dump()));
            }
            else setResult(utf8(Scan(spec).run(spec).dump()));
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};
}

void verifyDisplaySample(const std::string& options, int frame, const std::string& key)
{
    Scan check(Json::parse(options));
    check.frame(frame);
    const auto& row = check.rows.front();
    const auto& final = row.at("stages").at("final");
    if(row.at("sampleKey")!=key || row.at("holdState")!="hold")
        throw std::runtime_error("Displayed geometry changed since approval. Review it again.");
    if(final.at("selfPairs")!=0 ||
       (final.contains("nearest") && (final.at("nearest").at("touching")!=0 || final.at("nearest").at("near")!=0)) ||
       (final.contains("locked") && !final.at("locked").is_null() && final.at("locked").at("mm")>.01))
        throw std::runtime_error("Final pose failed contact or locked point verification.");
}

void* displayCommand() { return new DisplayCommand; }
}
