#include "support.h"

#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>

int wmain(int argc, wchar_t** argv)
{
    using namespace test_support;
    if(argc != 5) return 1;
    try
    {
        const auto modules = fs::absolute(argv[1]);
        const auto root = fs::absolute(argv[2]);
        const std::wstring name = argv[3];
        if(!fs::create_directories(root)) throw std::runtime_error("Existing experiment directory");
        const auto mode = name == L"fixed" ? Mode::fixed : name == L"lift" ? Mode::lift
                        : name == L"impossible" ? Mode::impossible : Mode::free;
        auto sheet = cloth(), base = tray();
        const int conflict = firstConflict(sheet, mode);
        if(conflict >= 0)
        {
            std::cerr << "Fixed contact conflict at step " << conflict << " vertex 0\n";
            return 2;
        }
        std::vector<physics::Body> bodies;
        if(mode != Mode::free)
        {
            auto& body = bodies.emplace_back();
            body.mesh = base;
            if(mode == Mode::fixed)
            {
                body.mesh.fixed.resize(base.rest.size()/3);
                std::iota(body.mesh.fixed.begin(), body.mesh.fixed.end(), 0u);
            }
            else
            {
                body.strength = std::stod(argv[4]);
                body.target = [&](int i) { return targetAt(base, mode, i); };
            }
        }
        std::ofstream csv(root / "contact.csv");
        csv.exceptions(std::ios::badbit | std::ios::failbit);
        csv << "step,newton,seconds,free_edge_m,goal_height_m,tracking_m,tracking_vertex,"
               "proxy_distance_m,proxy_margin_m,target_distance_m,signed_margin_m,lowest_vertex,"
               "cloth_face,proxy_face\n" << std::setprecision(12);
        physics::simulate(modules, root / "engine", sheet, dt, steps,
            [&](const physics::Step& step, const Positions& points) {
                csv << step.index << ',' << step.iterations << ',' << step.seconds << ','
                    << points.at(3*348+1);
                if(mode != Mode::free)
                {
                    const auto& body = step.bodies.at(0);
                    const auto s = measure(sheet, points, base, body.observed, body.target);
                    csv << ',' << body.target[1] << ',' << s.tracking.distance << ','
                        << s.tracking.vertex << ',' << s.proxy.distance << ','
                        << s.proxy.distance - radiusSum << ',' << s.target.distance << ','
                        << s.signedHeight - radiusSum << ',' << s.lowestPoint << ','
                        << s.proxy.firstFace << ',' << s.proxy.secondFace;
                }
                else csv << ",,,,,,,,,,";
                csv << std::endl;
            }, {}, bodies);
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
