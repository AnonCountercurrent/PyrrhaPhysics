// Geometry-only preview or a native CUDA run on disposable two-panel fixtures.
#include "landmarks.h"
#include "simulate.h"
#include <pyrrha/layers.h>
#include <nlohmann/json.hpp>
#include <fstream>
#include <iomanip>
#include <iostream>

namespace
{
using namespace pyrrha;
using namespace pyrrha::study;
using Json = nlohmann::json;

void ensure(bool ok, const std::string& message)
{
    if(!ok) throw std::invalid_argument(message);
}

void writeJson(const fs::path& path, const Json& data)
{
    std::ofstream out;
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out.open(path);
    out << data.dump(2) << '\n';
    out.close();
}

Json links(const Stitch& seam, const Geometry& points)
{
    Json rows = Json::array();
    for(const auto& x : seam.links())
    {
        Point edge;
        for(int k = 0; k < 3; ++k)
            edge[k] = (1.-x.mix)*points[x.edge0][k]+x.mix*points[x.edge1][k];
        rows.push_back({{"p",x.point},{"i",x.edge0},{"j",x.edge1},{"mix",x.mix},{"startFrame",x.start},
                        {"fromB",x.fromB},{"endFrame",seam.release()},{"closeFrames",seam.closeFrames},
                        {"stiffness",seam.stiffness},{"initialMm",distance(points[x.point],edge)},
                        {"slackMm",std::max(1.,1000.*seam.gap)}});
    }
    return rows;
}

void boundary(const physics::Sheet& sheet)
{
    auto edge = [](unsigned a, unsigned b) -> Mark { return {std::min(a,b),std::max(a,b)}; };
    std::map<Mark,int> counts;
    const auto& f = sheet.triangles;
    ensure(!f.empty() && f.size()%3 == 0, "Expected panel triangles");
    for(std::size_t i = 0; i < f.size(); i += 3)
        for(int k = 0; k < 3; ++k)
        {
            auto a = f[i+k], b = f[i+(k+1)%3];
            ensure(a < sheet.rest.size()/3 && a != b && ++counts[edge(a,b)] <= 2, "Invalid panel triangle");
        }
    for(const auto& seam : sheet.stitches)
        for(auto* ids : {&seam.a,&seam.b})
            for(std::size_t i = 1; i < ids->size(); ++i)
                ensure(counts[edge((*ids)[i-1],(*ids)[i])] == 1,
                       "Not a single boundary edge at "+std::to_string((*ids)[i]));
}

// Run the real mirror check with the two original, physical-arc bindings.
// Only the in-memory sheet is later given the experimental schedule.
std::string assemble(const fs::path& root, const physics::Sheet& sheet, unsigned base,
                     const Stitch& raw, bool swapSubmission)
{
    const auto count = static_cast<unsigned>(sheet.rest.size()/3);
    ensure(base > 0 && base < count, "Invalid garment split");
    Stitch local = raw;
    for(auto& v : local.a) ensure(v < base,"Side A has a foreign vertex");
    for(auto& v : local.b)
    {
        ensure(v >= base,"Side B has a foreign vertex");
        v -= base;
    }
    auto make = [&](unsigned first, unsigned last) {
        Spec spec;
        const bool second = first != 0;
        spec.clothId = spec.jobId = second ? "panelB" : "panelA";
        spec.backend = "uipc.cuda";
        spec.fps = 30;
        spec.start = 0;
        spec.end = 1;
        spec.vertices = last-first;
        auto& p = spec.physics.emplace();
        p.restFrame = 0;
        p.substeps = sheet.stitchSubsteps;
        p.bending = sheet.bending;
        p.gravityY = 0;
        auto seam = local;
        seam.peer = second ? "panelA" : "panelB";
        if(second)
        {
            std::swap(seam.a,seam.b);
            std::swap(seam.arcA,seam.arcB);
        }
        p.stitches.push_back(seam);
        for(auto v : sheet.fixed) if(first <= v && v < last) p.fixed.push_back(v-first);
        Indices triangles;
        for(std::size_t f = 0; f < sheet.triangles.size(); f += 3)
            if(first <= sheet.triangles[f] && sheet.triangles[f] < last)
                for(unsigned j = 0; j < 3; ++j)
                {
                    const auto v = sheet.triangles[f+j];
                    ensure(first <= v && v < last,"Triangle crosses garment blocks");
                    triangles.push_back(v-first);
                }
        Positions points(sheet.rest.begin()+3*first,sheet.rest.begin()+3*last);
        Capture stream(root/spec.jobId,spec,triangles);
        stream.append(points);
        stream.append(points);
        return stream.finish().directory/"job.json";
    };
    auto a = make(0,base);
    auto b = make(base,count);
    if(swapSubmission) std::swap(a,b);
    const auto pair = prepareLayers({a,b},root/"joined");
    const auto& simulation = pair.simulation;
    const auto& seams = simulation.spec.physics->stitches;
    ensure(seams.size() == 1 && seams.front().peer.empty() && seams.front().a == raw.a
           && seams.front().b == raw.b && seams.front().arcA == raw.arcA && seams.front().arcB == raw.arcB
           && simulation.triangles == sheet.triangles && seams.front().release() == raw.release()
           && seams.front().stiffness == raw.stiffness && seams.front().gap == raw.gap,
           "Unexpected joint stitch");
    ensure(verifyLayers({b,a},root/"joined").simulation.inputHash == simulation.inputHash,
           "Joint capture changed with submission order");
    return simulation.inputHash;
}

void run(const fs::path& modules, const fs::path& root, const Json& input,
         const physics::Sheet& sheet, unsigned base)
{
    const int frames = input.at("frames").get<int>();
    ensure(frames > 0 && frames <= 500, "Bad frame count");
    physics::Environment env;
    env.gravityY = 0.;
    env.contactResistance = input.value("resistance",env.contactResistance);
    env.maximumIterations = extendedNewtonLimit;
    env.velocityTolerance = input.value("velocityTolerance",strictVelocityTolerance);
    env.linearTolerance = linearTolerance;
    std::ofstream samples(root/"steps.bin",std::ios::binary), log(root/"steps.csv");
    for(auto f : {&samples,&log}) f->exceptions(std::ios::failbit | std::ios::badbit);
    log << "step,iterations,linear,trials,gapMm,selfPairs,selfConflicts,fixedMm\n" << std::setprecision(17);
    Indices left, right;
    for(auto i : sheet.triangles) (i < base ? left : right).push_back(i);
    ensure(!left.empty() && !right.empty() && left.size()%3 == 0 && right.size()%3 == 0,
           "Missing disjoint panels");
    for(std::size_t k = 0; k < sheet.triangles.size(); ++k)
        ensure((sheet.triangles[k]<base) == (k<left.size()),"Panel faces must stay in garment order");
    IndexedSurface a({sheet.rest,left}), b({sheet.rest,right}), all({sheet.rest,sheet.triangles});
    all.selfClearance(.001,.0005).requireClear();
    int peak = 0, total = 0, next = 1;
    samples.write(reinterpret_cast<const char*>(sheet.rest.data()),sheet.rest.size()*sizeof(float));
    auto observe = [&](const physics::Step& step, const Positions& x) {
        ensure(step.index == next++ && x.size() == sheet.rest.size(),"Step sequence changed");
        a.refit(x);
        b.refit(x);
        all.refit(x);
        const auto margin = 1000.*a.distanceTo(b).distance - 1.;
        const auto self = all.selfClearance(.001,.0005);
        double fixed = 0.;
        for(auto v : sheet.fixed)
            for(int k = 0; k < 3; ++k)
                fixed = std::max(fixed,1000.*std::abs(x[v*3+k]-sheet.rest[v*3+k]));
        peak = std::max(peak,step.iterations);
        total += step.iterations;
        samples.write(reinterpret_cast<const char*>(x.data()),x.size()*sizeof(float));
        log << step.index << ',' << step.iterations << ',' << step.work.linearIterations << ','
            << step.work.lineSearchTrials << ',' << margin << ',' << self.pairs << ',' << self.conflicts
            << ',' << fixed << '\n';
        ensure(margin > 0. && fixed <= 1.e-5 && !self.conflicts,
               "Seam contact or pin failure at step "+std::to_string(step.index));
    };
    const double dt = 1./(30*sheet.stitchSubsteps);
    const auto t = physics::simulate(modules,root/"engine",sheet,dt,frames*sheet.stitchSubsteps,
                                     observe,{}, {}, {},env);
    samples.close();
    log.close();
    writeJson(root/"summary.json",{{"newton",total},{"peak",peak},{"steps",next-1},{"stepS",dt},
              {"requestedResistance",env.contactResistance},{"advanceS",t.advance},{"linear",t.linearIterations},{"trials",t.lineSearchTrials},
              {"velocityTolerance",env.velocityTolerance},{"linearTolerance",env.linearTolerance}});
}
}

int wmain(int argc, wchar_t** argv)
{
    using namespace pyrrha;
    using namespace pyrrha::study;
    try
    {
        if(argc != 3 && argc != 4) throw std::invalid_argument("SCENE NEW_DIR [CUDA_MODULES]");
        const auto root = fs::absolute(argv[2]);
        const auto doc = Json::parse(std::ifstream(fs::path(argv[1])));
        ensure(doc.at("schema") == "study.seam.1","Unknown seam study");
        const auto points = doc.at("pointsMm").get<Geometry>();
        Stitch s;
        s.id = "study";
        s.a = doc.at("a").get<Indices>();
        s.b = doc.at("b").get<Indices>();
        s.stiffness = doc.value("stiffness",100.);
        s.gap = doc.value("slackMm",0.)*.001;
        s.delayFrames = doc.value("delayFrames",4);
        s.closeFrames = doc.value("closeFrames",10);
        s.holdFrames = doc.value("holdFrames",9);
        s.zipFrames = doc.value("zipFrames",16);
        Marks marks;
        for(const auto& m : doc.at("marks"))
        {
            ensure(m.is_array() && m.size()==2 && m[0].is_number_unsigned() && m[1].is_number_unsigned(),
                   "Expected two vertex numbers at mark "+std::to_string(marks.size()+1));
            marks.push_back(m.get<Mark>());
        }
        const auto order = doc.at("bOrder").get<std::string>();
        ensure(order == "forward" || order == "reverse","Choose B direction");
        const auto plan = preview(s,points,marks,order=="reverse");
        const auto& raw = plan.original;
        const auto& live = plan.temporary;
        Json ranges = Json::array();
        for(const auto& r : plan.intervals)
            ranges.push_back({{"first",r.begin},{"last",r.end},{"aMm",r.lengthA},{"bMm",r.lengthB},
                              {"ratio",r.lengthA/r.lengthB},{"p0",r.first},{"p1",r.last}});
        Json output{{"schema","study.seam.preview.1"},{"order",order},{"a",raw.a},{"b",raw.b},
                    {"costForwardMm2",plan.forwardCost},{"costReverseMm2",plan.reverseCost},
                    {"originalA",raw.arcA},{"originalB",raw.arcB},{"marks",marks},{"segments",ranges},
                    {"progressA",live.arcA},{"progressB",live.arcB},{"oldLinks",links(raw,points)},
                    {"links",links(live,points)},{"releaseFrame",live.release()}};
        physics::Sheet sheet;
        sheet.stitchSubsteps = doc.value("substeps",6);
        ensure(sheet.stitchSubsteps >= 1 && sheet.stitchSubsteps <= 32,"Bad substep count");
        sheet.stitches = {live};
        for(const auto& p : points)
            for(auto d : p)
            {
                ensure(std::isfinite(d) && std::abs(d) <= 1.e7,"Invalid vertex");
                sheet.rest.push_back(static_cast<float>(d*.001));
            }
        sheet.fixed = doc.value("fixed",Indices{});
        for(auto v : sheet.fixed) ensure(v < points.size(),"Fixed vertex outside sheet");
        sheet.bending = doc.value("bending",1.e-5);
        sheet.triangles = doc.value("triangles",Indices{});
        if(!sheet.triangles.empty() || argc == 4) boundary(sheet);
        const auto base = doc.value("secondVertex",0u);
        if(argc == 4) ensure(base > 0 && base < points.size(),"Expected panel offset");
        ensure(fs::create_directories(root),"Use a fresh study directory");
        if(doc.value("joint",false))
            output["jointInput"] = assemble(root,sheet,base,raw,doc.value("swapSubmission",false));
        writeJson(root/"preview.json",output);
        if(argc == 4) run(fs::absolute(argv[3]),root,doc,sheet,base);
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
