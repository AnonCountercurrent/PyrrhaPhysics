// Read-only check of wrap correspondence and clearance on two recorded takes.
#include <pyrrha/wrap.h>
#include <pyrrha/wrap_check.h>
#include <pyrrha/contact_cache.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iostream>
#include <numeric>
#include <random>
#include <stdexcept>

using namespace pyrrha;
using Clock = std::chrono::steady_clock;
using Json = nlohmann::json;

namespace
{
void check(bool ok, const char* text)
{
    if(!ok) throw std::runtime_error(text);
}
double ms(Clock::time_point start)
{
    return std::chrono::duration<double, std::milli>(Clock::now()-start).count();
}

struct Mesh
{
    Positions xyz;
    Indices faces, counts;
    Mesh(Positions xyz, Indices faces)
        : xyz(std::move(xyz)), faces(std::move(faces)), counts(this->faces.size()/3, 3) {}
    PolygonView polygon() const { return {xyz,counts,faces}; }
    SurfaceView surface() const { return {xyz,faces}; }
};

struct Take
{
    Job job;
    Result result;
    Mesh rest;

    explicit Take(const fs::path& path) :
        job(loadJob(path/"job.json")), result(loadResult(path/"result.json")),
        rest(inputFrame(job,job.spec.start), job.triangles)
    {
        check(job.inputHash == result.inputHash && job.spec.start == 0, "Wrong take");
    }
};

WrapBinding bindTimed(Json& trace, const Mesh& source, const Mesh& target, const WrapOptions& opt = {})
{
    auto start = Clock::now();
    auto report = bindWrap(source.surface(),target.polygon(),opt);
    trace["bind_ms"] = ms(start);
    if(!report.binding)
        throw std::runtime_error("Unbound vertices " + std::to_string(report.issues.size())
                                 + " first " + std::to_string(report.issues.at(0).vertex));
    auto& data = *report.binding;
    trace["entries"] = data.points.size();
    trace["entry_bytes"] = sizeof(WrapPoint);
    double far = 0;
    for(const auto& p : data.points) far = std::max(far,p.distance);
    trace["furthest_m"] = far;
    auto out = evaluateWrap(data,source.surface(),target.polygon());
    trace["rest_error_m"] = trackingError(out,target.xyz).distance;
    check(trace["rest_error_m"].get<double>() < 3.e-7, "Rest error");
    return std::move(data);
}

// Independent check directly from the integer material map. For offset
// samples only the oriented face normal is required, no tangent construction.
Positions truth(const Mesh& source, const WrapOptions& known, double normalDistance)
{
    Positions values;
    values.reserve(3*known.known.size());
    for(const auto& m : known.known)
    {
        double p[3][3], v[3]{}, u[3], w[3], n[3], length2 = 0;
        for(int k = 0; k < 3; ++k)
        {
            for(int j = 0; j < 3; ++j)
            {
                p[j][k] = source.xyz.at(3*source.faces.at(3*m.face+j)+k);
                v[k] += p[j][k]*m.barycentric[j];
            }
            u[k] = p[1][k]-p[0][k];
            w[k] = p[2][k]-p[0][k];
        }
        for(int k = 0; k < 3; ++k)
        {
            int j = (k+1)%3, l = (k+2)%3;
            n[k] = u[j]*w[l] - u[l]*w[j];
            length2 += n[k]*n[k];
        }
        for(int k = 0; k < 3; ++k)
            values.push_back(float(v[k]+normalDistance*n[k]/std::sqrt(length2)));
    }
    return values;
}

Mesh reversed(const Mesh& coarse, const Positions& dense)
{
    auto ids = coarse.faces;
    auto count = static_cast<std::uint32_t>(coarse.xyz.size()/3);
    for(auto& id : ids) id = count-1-id;
    Positions points(coarse.xyz.size());
    for(std::uint32_t i = 0; i < count; ++i)
        for(int k = 0; k < 3; ++k) points[3*i+k] = dense.at(3*(count-1-i)+k);
    return {std::move(points),std::move(ids)};
}

void stress(Json& stats, const Mesh& source, const Mesh& dense, const WrapOptions& known)
{
    Positions layers;
    Indices triangles;
    for(int layer = 0; layer < 9; ++layer)
    {
        const auto base = static_cast<std::uint32_t>(layers.size()/3);
        for(auto v : dense.faces) triangles.push_back(base+v);
        auto points = truth(source,known,(layer-4)*0.00025);
        layers.insert(layers.end(),points.begin(),points.end());
    }
    Mesh target(std::move(layers),std::move(triangles));
    auto binding = bindTimed(stats,source,target);
    std::vector<double> times;
    for(int i = 0; i < 21; ++i)
    {
        auto start = Clock::now();
        auto out = evaluateWrap(binding,source.surface(),target.polygon());
        times.push_back(ms(start));
        check(trackingError(out,target.xyz).distance < 3e-7, "Stress error");
    }
    std::sort(times.begin(),times.end());
    stats["median_ms"] = times[10];
    stats["p95_ms"] = times[19];
}

// Repair is tested on a copy of the downsampled mesh. Cross-check every
// success with a fresh one-sided traversal, independent of the refit tree.
struct RepairProbe
{
    std::vector<Positions> deltas;
    std::vector<Json> rows;
    double limit;
    std::size_t failed = 0;

    RepairProbe(std::size_t count, double limit) : deltas(count), rows(count), limit(limit) {}

    void run(int t, SurfaceView target, const std::vector<ContactFrame>& bodies,
             const std::vector<Indices>& indices)
    {
        std::vector<WrapObstacle> obstacles;
        for(std::size_t i = 0; i < bodies.size(); ++i)
            obstacles.push_back({{bodies[i].target,indices.at(i)},0.001});
        auto& row = rows[t];
        auto start = Clock::now();
        auto inspection = checkWrap(target,obstacles);
        row["inspect_ms"] = ms(start);
        start = Clock::now();
        auto test = checkWrap(target,obstacles,{limit});
        row["repair_ms"] = ms(start);
        row["state"] = static_cast<int>(test.state);
        row["passes"] = test.passes;
        row["max_m"] = test.displacement.distance;
        row["vertex"] = test.displacement.vertex;
        row["body"] = test.obstacle;
        if(test.damagedFace) row["damaged"] = *test.damagedFace;
        for(std::size_t i = 0; i < bodies.size(); ++i)
        {
            auto before = surfaceDistance(target,obstacles[i].mesh);
            check(before.distance == test.before[i].distance &&
                  before.distance == inspection.before[i].distance,"Initial distance mismatch");
            row["before_m"].push_back(before.distance);
            row["after_m"].push_back(test.after[i].distance);
        }
        if(test.output.empty()) { ++failed; return; }
        check(test.displacement.distance <= limit, "Exceeded limit");
        for(std::size_t i = 0; i < bodies.size(); ++i)
        {
            auto after = surfaceDistance({test.output,target.triangles},obstacles[i].mesh);
            check(after.distance == test.after[i].distance && after.distance >= obstacles[i].gap,
                  "Published an unsafe mesh");
        }
        auto& change = deltas[t];
        change.resize(target.positions.size());
        double sum = 0;
        int active = 0;
        for(std::size_t i = 0; i < change.size(); i += 3)
        {
            double local = 0;
            for(int j = 0; j < 3; ++j)
            {
                change[i+j] = test.output[i+j]-target.positions[i+j];
                local += double(change[i+j])*change[i+j];
            }
            if(local > 0) ++active;
            sum += local;
        }
        row["moved"] = active;
        row["rms_m"] = std::sqrt(3*sum/change.size());
        auto normal = [&](const Positions& points, std::size_t f) {
            auto get = [&](int c, int k) { return double(points[3*target.triangles[3*f+c]+k]); };
            double area2 = 0;
            std::array<double,3> n;
            for(int i = 0; i < 3; ++i)
            {
                int j = (i+1)%3, k = (i+2)%3;
                n[i] = (get(1,j)-get(0,j))*(get(2,k)-get(0,k))
                     - (get(2,j)-get(0,j))*(get(1,k)-get(0,k));
                area2 += n[i]*n[i];
            }
            for(double& x : n) x /= std::sqrt(area2);
            return n;
        };
        double worst = 1;
        for(std::size_t i = 0; i < target.triangles.size()/3; ++i)
        {
            auto a = normal(target.positions,i), b = normal(test.output,i);
            worst = std::min(worst,std::inner_product(a.begin(),a.end(),b.begin(),0.0));
        }
        row["angle_deg"] = std::acos(worst)*180.0/3.141592653589793;
    }

    Json report()
    {
        for(std::size_t t = 1; t < deltas.size(); ++t)
        {
            if(deltas[t].empty() || deltas[t-1].empty()) continue;
            auto change = trackingError(deltas[t],deltas[t-1]);
            rows[t]["step_m"] = change.distance;
            rows[t]["step_vertex"] = change.vertex;
            if(t >= 2 && !deltas[t-2].empty())
            {
                auto d = deltas[t-1];
                for(std::size_t k = 0; k < d.size(); ++k)
                    d[k] = 2*d[k]-deltas[t-2][k];
                rows[t]["second_m"] = trackingError(deltas[t],d).distance;
            }
        }
        return {{"failed",failed},{"limit_m",limit},{"frames",rows}};
    }
};
}

int wmain(int argc, wchar_t** argv)
try
{
    if(argc < 5 || argc > 6) throw std::invalid_argument("WrapProbe low_job high_job mapping.json new_report.json [repair_limit_mm]");
    const fs::path report = argv[4];
    check(!fs::exists(report),"Choose a new report");
    Take low(argv[1]), high(argv[2]);
    check(low.job.spec.end == high.job.spec.end, "Frame ranges differ");
    auto mapping = Json::parse(std::ifstream(fs::path(argv[3])));
    auto segments = mapping.at("segments").get<int>();
    check(segments > 0 && high.job.spec.vertices == mapping.at("parent").size(),"Bad parent map");
    WrapOptions map;
    for(const auto& x : mapping.at("parent"))
    {
        auto v = x.get<std::array<std::uint32_t,4>>();
        map.known.push_back({v[0],{double(v[1])/segments,double(v[2])/segments,double(v[3])/segments}});
    }
    auto reverse = reversed(low.rest,high.rest.xyz);
    check(reverse.xyz == reversed(low.rest,low.rest.xyz).xyz, "Different shared rest positions");
    check(trackingError(truth(low.rest,map,0),high.rest.xyz).distance < 3.e-7, "Bad mapping");
    Json stats;
    stats["source_jobs"] = {low.job.spec.jobId,high.job.spec.jobId};
    auto coarse = bindTimed(stats["reversed"],high.rest,reverse);
    auto nearest = bindTimed(stats["nearest"],low.rest,high.rest);
    auto known = bindTimed(stats["materials"],low.rest,high.rest,map);
    Mesh plus(truth(low.rest,map,0.001),high.rest.faces);
    Mesh minus(truth(low.rest,map,-0.001),high.rest.faces);
    auto outer = bindTimed(stats["outer"],low.rest,plus,map);
    auto inner = bindTimed(stats["inner"],low.rest,minus,map);
    stress(stats["replicated"],low.rest,high.rest,map);
    std::mt19937 seed(2851);
    std::vector<int> frames(low.job.spec.end+1);
    std::iota(frames.begin(),frames.end(),0);
    std::shuffle(frames.begin(),frames.end(),seed);
    ContactCache cache(high.result);
    IndexedSurface target(reverse.surface()), original(high.rest.surface());
    std::optional<RepairProbe> repair;
    if(argc == 6) repair.emplace(frames.size(),0.001*std::stod(argv[5]));
    double worst = 0;
    for(int t : frames)
    {
        Mesh source(outputFrame(low.result,t),low.job.triangles);
        Mesh fine(outputFrame(high.result,t),high.job.triangles);
        Json frame;
        auto start = Clock::now();
        auto output = evaluateWrap(coarse,fine.surface(),reverse.polygon());
        frame["reversed_ms"] = ms(start);
        auto reference = reversed(low.rest,fine.xyz);
        frame["reversed_error_m"] = trackingError(output,reference.xyz).distance;
        check(reference.xyz == output, "Shared vertex trajectories must be identical");
        auto expected = truth(source,map,0);
        for(auto name : {"nearest","materials","inner","outer"})
        {
            std::string key(name);
            auto& bind = key=="nearest" ? nearest : key=="materials" ? known : key=="inner" ? inner : outer;
            start = Clock::now();
            auto dense = evaluateWrap(bind,source.surface(),high.rest.polygon());
            frame[key+"_ms"] = ms(start);
            auto error = trackingError(dense,key=="inner" ? truth(source,map,-0.001) :
                                             key=="outer" ? truth(source,map,0.001) : expected);
            worst = std::max(worst,error.distance);
            frame[key+"_error_m"] = error.distance;
            frame[key+"_vertex"] = error.vertex;
        }
        target.refit(output);
        original.refit(fine.xyz);
        auto bodies = cache.read(t);
        if(repair) repair->run(t,{output,reverse.faces},bodies,cache.triangles());
        for(std::size_t i = 0; i < bodies.size(); ++i)
        {
            IndexedSurface body({bodies[i].target,cache.triangles().at(i)});
            auto co = target.distanceTo(body), hi = original.distanceTo(body);
            frame["clearance"].push_back({{"target_m",co.distance},{"source_m",hi.distance},
                                          {"target_face",co.firstFace},{"body_face",co.secondFace}});
        }
        frame["frame"] = t;
        stats["frames"].push_back(frame);
    }
    if(repair)
    {
        stats["repair"] = repair->report();
        std::cout << "Frames that could not be repaired: " << repair->failed << '\n';
    }
    stats["worst_error_m"] = worst;
    std::ofstream out(report);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out << stats.dump(2) << '\n';
    std::cout << "Checked " << frames.size() << " shuffled frames, max difference " << worst << " m\n";
    check(worst < 0.000002,"Excessive material error");
    return 0;
}
catch(const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
