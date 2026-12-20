#include "support.h"

#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>

namespace
{
using namespace test_support;
constexpr double interval = 1.0/180;
constexpr unsigned frameCount = 80;

void append(physics::Sheet& first, const physics::Sheet& second)
{
    const auto offset = static_cast<unsigned>(first.rest.size()/3);
    first.rest.insert(first.rest.end(), second.rest.begin(), second.rest.end());
    for(auto i : second.triangles) first.triangles.push_back(offset+i);
    for(auto i : second.fixed) first.fixed.push_back(offset+i);
}

double mean(const Positions& xyz, unsigned k, unsigned begin, unsigned end)
{
    double total = 0;
    for(auto i = begin; i < end; ++i) total += xyz[3*i+k];
    return total/(end-begin);
}

void hold(physics::Sheet& mesh)
{
    mesh.fixed.resize(mesh.rest.size()/3);
    std::iota(mesh.fixed.begin(), mesh.fixed.end(), 0u);
}

physics::Body belt(double center, double friction)
{
    physics::Body body;
    body.friction = friction;
    body.mesh = panel(9, 9, 0.04, center-0.161, -0.162, 0);
    body.target = [rest=body.mesh.rest](int i) {
        auto pos = rest;
        const float delta = float(0.18*interval*std::max(0, i-20));
        for(std::size_t k = 0; k < pos.size(); k += 3) pos[k] += delta;
        return pos;
    };
    return body;
}
}

int wmain(int argc, wchar_t** argv)
{
    using namespace test_support;
    if(argc != 8 && argc != 11) return 1;
    try
    {
        const auto root = fs::absolute(argv[2]);
        if(!fs::create_directories(root)) throw std::runtime_error("Existing output directory");
        const std::wstring mode = argv[3];
        physics::Environment environment{std::stod(argv[4]), std::stoi(argv[5]) != 0};
        if(argc == 11)
        {
            environment.velocityTolerance = std::stod(argv[8]);
            environment.linearTolerance = std::stod(argv[9]);
            environment.minimumIterations = std::stoi(argv[10]);
        }
        const double mu = std::stod(argv[6]), mu2 = std::stod(argv[7]);
        std::vector<physics::Body> bodies;
        physics::Sheet sheet = panel(6,6,0.015,-0.038,-0.036,0.014);
        const auto first = static_cast<unsigned>(sheet.rest.size()/3);
        if(mode == L"stack")
        {
            // The small free patch and larger fixed patch belong to one sheet.
            auto shelf = panel(8,8,0.024,-0.084,-0.084,0.018);
            hold(shelf);
            for(unsigned j = 0; j < first; ++j) sheet.rest[3*j+1] += 0.024f;
            append(sheet,shelf);
            auto& floor = bodies.emplace_back();
            floor.mesh = panel(9,9,0.04,-0.163,-0.161,0);
            hold(floor.mesh);
        }
        else if(mode == L"slide" || mode == L"twin")
        {
            if(mode == L"twin")
            {
                sheet = panel(6,6,0.015,-0.248,-0.036,0.014);
                append(sheet,panel(6,6,0.015,0.172,-0.036,0.014));
                bodies.push_back(belt(-0.21,mu));
                bodies.push_back(belt(0.21,mu2));
            }
            else bodies.push_back(belt(0,mu));
        }
        else if(mode != L"fall") throw std::invalid_argument("Unknown experiment");
        std::ofstream csv(root / "steps.csv");
        csv.exceptions(std::ios::badbit | std::ios::failbit);
        csv << "step,newton,seconds,dx_m,dx_other_m,height_m,lowest_m,tracking_m,external_gap_m\n"
            << std::setprecision(13);
        const auto count = static_cast<unsigned>(sheet.rest.size()/3);
        physics::simulate(fs::absolute(argv[1]), root / "engine", sheet, interval, frameCount,
            [&](const physics::Step& step, const Positions& p) {
                const double dx = mean(p,0,0,first)-mean(sheet.rest,0,0,first);
                const double other = count==first ? 0 : mean(p,0,first,count)-mean(sheet.rest,0,first,count);
                double minY = p[1], tracking = 0, gap = 1e10;
                for(unsigned i=1; i<first; ++i) minY=std::min(minY, double(p[3*i+1]));
                for(std::size_t b=0; b<bodies.size(); ++b)
                {
                    const auto& state = step.bodies[b];
                    tracking = std::max(tracking, trackingError(state.observed,state.target).distance);
                    const auto& m = bodies[b].mesh;
                    for(const auto* surface : {&state.observed, &state.target})
                    {
                        auto closest = surfaceDistance({p,sheet.triangles},{*surface,m.triangles});
                        gap = std::min(gap, closest.distance-sheet.radius-m.radius);
                    }
                }
                csv << step.index << ',' << step.iterations << ',' << step.seconds << ','
                    << dx << ',' << other << ',' << mean(p,1,0,first) << ',' << minY << ','
                    << tracking << ',';
                if(!bodies.empty()) csv << gap;
                csv << '\n';
            }, {}, bodies, {}, environment);
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
