// Offline timing of exact contact distances on immutable, recorded whole frames.
#include <pyrrha/clearance.h>
#include <pyrrha/contact_cache.h>

#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;
using Clock = std::chrono::steady_clock;

int wmain(int argc, wchar_t** argv)
try
{
    if(argc < 3 || argc > 4) throw std::invalid_argument("ClearanceProbe job_directory output.csv [stride]");
    const fs::path directory = argv[1], report = argv[2];
    const int stride = argc == 4 ? std::stoi(argv[3]) : 1;
    if(stride < 1 || fs::exists(report)) throw std::invalid_argument("Use a positive stride and a new report");
    const auto job = loadJob(directory/"job.json");
    const auto result = loadResult(directory/"result.json");
    if(job.inputHash != result.inputHash) throw std::runtime_error("Input changed");
    ContactCache cache(result);
    if(cache.triangles() != job.colliderTriangles || job.colliderTriangles.empty())
        throw std::runtime_error("Different recorded topology");
    std::ofstream out(report);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out << "frame,collider,observed,distance_m,first_face,second_face,seconds\n" << std::setprecision(17);
    double elapsed = 0;
    int frames = 0;
    std::optional<IndexedSurface> fabric;
    std::vector<IndexedSurface> surfaces;
    for(int t = result.spec.start; t <= result.spec.end; t += stride)
    {
        const auto cloth = outputFrame(result,t);
        const auto bodies = cache.read(t);
        const auto prepare = Clock::now();
        if(!fabric) fabric.emplace(SurfaceView{cloth, job.triangles});
        else fabric->refit(cloth);
        const double setup = std::chrono::duration<double>(Clock::now()-prepare).count();
        ++frames;
        auto face = [](const Indices& ids, std::size_t f) {
            return Indices{ids.at(3*f),ids.at(3*f+1),ids.at(3*f+2)};
        };
        for(std::size_t i = 0; i < bodies.size(); ++i)
            for(int side : {1,0})
            {
                const auto& mesh = side ? bodies[i].observed : bodies[i].target;
                const auto start = Clock::now();
                auto index = 2*i + 1-side;
                if(index == surfaces.size()) surfaces.emplace_back(SurfaceView{mesh,job.colliderTriangles[i]});
                else surfaces[index].refit(mesh);
                const auto closest = fabric->distanceTo(surfaces[index]);
                // Charge the shared cloth build/refit once per frame.
                const double seconds = std::chrono::duration<double>(Clock::now()-start).count()
                                       + (index == 0 ? setup : 0.0);
                elapsed += seconds;
                const auto witness = surfaceDistance({cloth, face(job.triangles,closest.firstFace)},
                    {mesh, face(job.colliderTriangles[i],closest.secondFace)});
                if(witness.distance != closest.distance)
                    throw std::runtime_error("Reported faces do not attain the measured distance");
                out << t << ',' << i << ',' << side << ',' << closest.distance << ','
                    << closest.firstFace << ',' << closest.secondFace << ',' << seconds << '\n';
            }
    }
    std::cout << job.spec.vertices << " vertices, " << frames << " frames, "
              << elapsed << " seconds, " << elapsed*1000/frames << " ms per frame\n";
    return 0;
}
catch(const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
