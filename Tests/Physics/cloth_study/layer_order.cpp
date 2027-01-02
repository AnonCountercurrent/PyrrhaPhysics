// Read-only, five finite line segments in the captured rest geometry.
// This executable can neither start a job nor move or publish any geometry.
#include <pyrrha/layer_order.h>
#include <pyrrha/layers.h>
#include <nlohmann/json.hpp>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>

namespace
{
using namespace pyrrha;
using Json = nlohmann::json;
using V = Point3d;

void check(bool ok,const std::string& message)
{
    if(!ok) throw std::invalid_argument(message);
}

V vec(const Json& value, double scale = 1.)
{
    check(value.is_array() && value.size()==3,"Expected three coordinates");
    auto v = value.get<V>();
    for(auto& x : v)
    {
        x *= scale;
        check(std::isfinite(x),"Nonfinite coordinate");
    }
    return v;
}

struct Layer
{
    Job job;
    Positions rest;
    SurfaceView mesh() const { return {rest,job.triangles}; }
    double thickness() const { return job.spec.physics->thickness; }
};

Layer layer(const Json& data, const fs::path& base)
{
    Layer v;
    auto& s = v.job.spec;
    if(data.contains("job"))
    {
        v.job = loadJob(fs::absolute(base/fs::u8path(data.at("job").get<std::string>())));
        check(s.physics && s.physics->restFrame==s.start,"Use a captured rest start");
        v.rest = inputFrame(v.job,s.start);
    }
    else
    {
        s.clothId = s.jobId = data.at("id").get<std::string>();
        s.start = data.at("frame").get<int>();
        s.end = s.start+1;
        s.backend = "uipc.cuda";
        auto& p = s.physics.emplace();
        p.restFrame = s.start;
        p.thickness = .001*data.at("thicknessMm").get<double>();
        check(!s.clothId.empty() && p.thickness>0 && std::isfinite(p.thickness),"Bad garment");
        for(auto& q : data.at("pointsMm"))
            for(double x : vec(q,.001)) v.rest.push_back(static_cast<float>(x));
        s.vertices = static_cast<unsigned>(v.rest.size()/3);
        v.job.triangles = data.at("triangles").get<Indices>();
        check(!v.job.triangles.empty() && v.job.triangles.size()%3==0,"Missing triangles");
        for(auto id : v.job.triangles) check(id < s.vertices,"Out-of-range face index");
        v.job.topologyHash = topologyHash(s.vertices,v.job.triangles);
        validateSurface(v.rest,v.job.triangles);
    }
    return v;
}

std::vector<Positions> targets(const Layer& a,const Layer& b)
{
    std::vector<Positions> result;
    check(a.job.spec.hasMotion()==b.job.spec.hasMotion(),"Different motion capture");
    if(a.job.spec.hasMotion())
    {
        const auto x = motionSample(a.job,0);
        check(x==motionSample(b.job,0),"Different initial collider positions");
        std::size_t start = 0;
        for(const auto& c : a.job.spec.physics->colliders)
        {
            const auto end = start+3ull*c.vertices;
            check(end<=x.size(),"Truncated initial collider");
            result.emplace_back(x.begin()+start,x.begin()+end);
            start = end;
        }
        check(start==x.size(),"Trailing initial collider");
    }
    return result;
}

Json preview(const Json& input, const fs::path& base)
{
    const auto& layers = input.at("layers");
    check(input.at("schema")=="study.order.1" && layers.is_array() && layers.size()==2,"Expected two layers");
    check(layers[0].contains("job")==layers[1].contains("job"),"Mixed layer sources");
    auto a = layer(layers[0],base), b = layer(layers[1],base);
    const auto inner = input.at("inner").get<std::string>();
    check(a.job.spec.clothId==inner || b.job.spec.clothId==inner,"Unknown inner garment");
    if(a.job.spec.clothId!=inner) std::swap(a,b);
    auto start = inspectLayerStart(a.job,a.rest,b.job,b.rest,targets(a,b));
    const auto& c = start.layers;
    const double required = 500.*(a.thickness()+b.thickness());
    Json regions = Json::array();
    check(input.at("regions").is_array() && !input.at("regions").empty(),"Choose a local region");
    for(const auto& r : input.at("regions"))
        regions.push_back(Json::parse(inspectLayerOrder({a.job.spec.clothId,a.mesh(),a.thickness()},
                                                       {b.job.spec.clothId,b.mesh(),b.thickness()},r.dump())));
    return {{"schema","study.order.result.1"},{"frame",a.job.spec.start},
            {"inner",inner},{"outer",b.job.spec.clothId},{"innerTopology",a.job.topologyHash},
            {"outerTopology",b.job.topologyHash},{"innerHash",a.job.inputHash},{"outerHash",b.job.inputHash},
            {"regions",regions},{"clearance",{{"layersClear",c.clear()},{"allClear",start.clear()},
             {"distanceMm",1000*c.closest.distance},{"gapMm",1000*c.closest.distance-required},
             {"requiredMm",1000*c.required},{"innerFace",c.closest.firstFace},{"outerFace",c.closest.secondFace}}}};
}
}

int wmain(int argc, wchar_t** argv)
{
    using namespace pyrrha;
    try
    {
        check(argc==3,"REQUEST NEW_RESULT");
        auto file = fs::absolute(argv[1]);
        const auto out = fs::absolute(argv[2]);
        check(!fs::exists(out),"Use a fresh result path");
        const auto value = preview(Json::parse(std::ifstream(file)),file.parent_path());
        std::ofstream dest(out);
        dest.exceptions(std::ios::failbit|std::ios::badbit);
        dest << value.dump(2) << '\n';
        dest.close();
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
