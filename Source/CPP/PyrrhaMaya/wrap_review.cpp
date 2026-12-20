#include "wrap_review.h"
#include "mesh_utils.h"
#include "scene.h"

#include <pyrrha/wrap_check.h>
#include <nlohmann/json.hpp>

#include <maya/MArrayDataHandle.h>
#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MUuid.h>

#include <cmath>
#include <sstream>

namespace pyrrha::maya
{
namespace
{
using W = WrapNode;
using Json = nlohmann::json;

struct Geometry
{
    Positions xyz;
    double rounding = 0;
    Indices indices, polygons;

    SurfaceView view() const { return {xyz,indices}; }
};

Geometry triangulate(const MObject& data, const MMatrix& matrix)
{
    MStatus status;
    MFnMesh fn(data,&status);
    check(status,"Read displayed mesh");
    Geometry mesh;
    mesh.xyz = worldPoints(data,matrix,&mesh.rounding);
    MIntArray counts, ids;
    check(fn.getTriangles(counts,ids),"Read actual display triangles");
    for(unsigned i=0; i<counts.length(); ++i)
    {
        if(counts[i]<=0) throw std::runtime_error("Missing target tessellation.");
        for(int j=0; j<counts[i]; ++j) mesh.polygons.push_back(i);
    }
    if(ids.length()!=mesh.polygons.size()*3)
        throw std::runtime_error("Unexpected target tessellation.");
    for(unsigned j=0; j<ids.length(); ++j) mesh.indices.push_back(ids[j]);
    return mesh;
}

struct Body
{
    std::string id;
    Geometry geometry;
};

std::vector<Body> readBodies(MObject node, MDataBlock& data)
{
    std::istringstream records(data.inputValue(W::bodyList).asString().asUTF8());
    MStatus status;
    auto inputs = data.inputArrayValue(W::bodyMesh,&status);
    check(status,"Read inspection surfaces");
    auto matrices = data.inputArrayValue(W::bodyMatrix,&status);
    check(status,"Read inspection transforms");
    std::vector<Body> list;
    std::string id,parent,hash;
    while(records>>id)
    {
        if(!(records>>parent>>hash)) throw std::runtime_error("Incomplete obstacle list.");
        const auto i = static_cast<unsigned>(list.size());
        check(inputs.jumpToElement(i),"Missing inspection mesh");
        check(matrices.jumpToElement(i),"Missing inspection matrix");
        auto shape = MPlug(node,W::bodyMesh).elementByLogicalIndex(i).source();
        auto matrix = MPlug(node,W::bodyMatrix).elementByLogicalIndex(i).source();
        if(shape.isNull() || matrix.isNull() ||
           MFnDependencyNode(shape.node()).uuid().asString().asUTF8()!=id ||
           MFnDependencyNode(matrix.node()).uuid().asString().asUTF8()!=parent ||
           MFnDagNode(shape.node()).isInstanced(true) ||
           MFnDagNode(shape.node()).parent(0)!=matrix.node() ||
           shape!=plug(shape.node(),"outMesh") ||
           matrix!=plug(matrix.node(),"worldMatrix").elementByLogicalIndex(0))
            throw std::runtime_error("Missing or replaced inspection surface "+std::to_string(i)+".");
        auto mesh = inputs.inputValue(&status).asMesh();
        check(status,"Read inspection mesh");
        auto world = matrices.inputValue(&status).asMatrix();
        check(status,"Read inspection matrix");
        auto& body = list.emplace_back();
        body.id = id;
        std::uint32_t count = 0;
        body.geometry.indices = meshIndices(mesh,count);
        if(hash!=topologyHash(count,body.geometry.indices))
            throw std::runtime_error("Inspection topology changed on surface "+std::to_string(i)+".");
        body.geometry.xyz = worldPoints(mesh,checkedMatrix(world),&body.geometry.rounding);
    }
    if(list.empty()) throw std::runtime_error("No inspection surfaces. Choose them again.");
    return list;
}

const char* label(WrapState state)
{
    switch(state)
    {
    case WrapState::unchecked: return "unchecked";
    case WrapState::clear: return "clear";
    case WrapState::adjusted: return "adjusted";
    case WrapState::intersection: return "intersection";
    case WrapState::tooClose: return "tooClose";
    case WrapState::locked: return "locked";
    case WrapState::limit: return "limit";
    case WrapState::deformation: return "deformation";
    case WrapState::stalled: return "stalled";
    }
    return "invalid";
}

// Each point on a triangle is a convex combination of its vertices.
// Rounding can move the two surfaces toward each other by at most the
// sum of their respective largest vertex errors, even on an edge.
double uncertainty(double targetError, const Body& body)
{
    return targetError+body.geometry.rounding+1e-10;
}

void describe(WrapReview& review, const Geometry& target, const std::vector<Body>& bodies,
              const WrapCheck& test, double gap, double limit, double displayedError)
{
    const bool applied = test.state==WrapState::adjusted;
    auto witness = [&](const Clearance& c,double margin) {
        return Json{{"mm",1000*c.distance},{"lowerMm",1000*std::max(0.0,c.distance-margin)},
                    {"triangle",c.firstFace},
                    {"polygon",target.polygons.at(c.firstFace)},{"bodyFace",c.secondFace}};
    };
    review.state = label(test.state);
    Json report{{"state",label(test.state)},{"gapMm",1000*gap},{"limitMm",1000*limit},
                {"passes",test.passes},{"maxMm",applied ? 1000*test.displacement.distance : 0},
                {"attemptMm",1000*test.displacement.distance},{"vertex",test.displacement.vertex},
                {"worst",test.obstacle}};
    if(test.damagedFace) report["damagedPolygon"] = target.polygons.at(*test.damagedFace);
    for(std::size_t i=0; i<bodies.size(); ++i)
        report["bodies"].push_back({{"id",bodies[i].id},{"before",witness(test.before.at(i),uncertainty(target.rounding,bodies[i]))},
            {"display",witness(applied ? test.after.at(i) : test.before.at(i),
                               uncertainty(displayedError,bodies[i]))}});
    review.report = utf8(report.dump());
}
}

MObject reviewWrap(const MObject& node, MDataBlock& data, const MObject& raw,
                   const MMatrix& transform, const std::vector<double>& weights,
                   double strength, WrapReview& review)
{
    try
    {
        const auto mode = data.inputValue(W::contactMode).asShort();
        if(mode==0) return raw;
        const double gap = 0.001*data.inputValue(W::clearance).asDouble();
        const double limit = mode==2 ? 0.001*data.inputValue(W::limit).asDouble() : 0.0;
        if((mode!=1 && mode!=2) || (mode==2 && !(limit>0)))
            throw std::runtime_error("Invalid inspection mode or displacement limit.");
        auto bodies = readBodies(node,data);
        std::vector<WrapObstacle> surfaces;
        auto target = triangulate(raw,transform);
        double displayedError = target.rounding;
        for(auto& body : bodies)
            surfaces.push_back({body.geometry.view(),gap+uncertainty(target.rounding,body)});
        WrapRepair options{limit};
        for(std::uint32_t i=0; i<weights.size(); ++i)
            if(!strength || !weights[i]) options.locked.push_back(i);
        auto test = checkWrap(target.view(),surfaces,options);
        MObject result = raw;
        if(test.state==WrapState::adjusted)
        {
            // Preserve unmoved local points exactly. Check again after the
            // round trip through Maya, including its actual tessellation.
            std::vector<double> moved(weights.size(),0.0);
            for(std::size_t j=0; j<test.output.size(); ++j)
                if(test.output[j]!=target.xyz[j]) moved[j/3]=1;
            result = positionedMesh(raw,test.output,transform.inverse(),moved);
            auto actual = triangulate(result,transform);
            if(actual.indices!=target.indices || actual.polygons!=target.polygons)
                throw std::runtime_error("Correction changed the target triangulation.");
            displayedError = actual.rounding;
            for(std::size_t i=0; i<surfaces.size(); ++i)
                surfaces[i].gap = gap+uncertainty(displayedError,bodies[i]);
            auto verified = checkWrap(actual.view(),surfaces);
            if(verified.state!=WrapState::clear)
                throw std::runtime_error("Displayed correction does not meet the requested clearance.");
            test.displacement = trackingError(actual.xyz,target.xyz);
            if(test.displacement.distance+displayedError+target.rounding>limit ||
               damagedWrapFace(target.view(),actual.xyz))
                throw std::runtime_error("Displayed correction exceeded the geometry limits.");
            for(auto i : options.locked)
                for(int j=0; j<3; ++j)
                    if(actual.xyz[i*3+j]!=target.xyz[i*3+j])
                        throw std::runtime_error("Locked wrap vertex changed during correction.");
            test.after = std::move(verified.after);
        }
        describe(review,target,bodies,test,gap,limit,displayedError);
        return result;
    }
    catch(const std::exception& e)
    {
        review.state = "invalid";
        review.report = utf8(Json{{"state","invalid"},{"reason",e.what()}}.dump(
            -1,' ',false,Json::error_handler_t::replace));
        return raw;
    }
}
}
