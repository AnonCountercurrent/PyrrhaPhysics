#include <pyrrha/bake_job.h>
#include "mesh_io.h"
#include "guard_refine.h"

#include <chrono>
#include <iomanip>
#include <iostream>

int wmain(int argc, wchar_t** argv)
try
{
    using namespace fixture;
    using Clock = std::chrono::steady_clock;
    if ((argc != 3 && argc != 6 && argc != 10 && argc != 11) || fs::exists(argv[2]))
        throw std::runtime_error("FitPoseProbe snapshot.json new-output.bin [steps penalty budget-mm]");
    PoseSettings settings;
    if (argc >= 6)
    {
        settings.guard.steps = std::stoi(argv[3]);
        settings.guard.smooth = std::stod(argv[4]);
        settings.guard.budget = .001 * std::stod(argv[5]);
    }
    BakeInput input(argv[1]);
    auto pose = input.sample(0);
    const auto& mesh = input.mesh();
    const auto& cache = input.cache();
    Job job = loadJob(cache.directory / "job.json");
    if (job.spec.end != pose.frame || job.inputHash != cache.inputHash || job.colliderTriangles.size() != 1)
        throw std::runtime_error("Expected one body at final pose");
    auto body = motionSample(job, job.spec.motionSamples() - 1);
    auto packed = [](const std::vector<double>& points) {
        Positions v;
        v.reserve(points.size());
        for (double x : points)
            v.push_back(static_cast<float>(x));
        return v;
    };
    auto high = packed(pose.sourcePoints), low = packed(pose.receiverPoints);
    PoseSurfaces s{mesh.source(),
                   mesh.receiver(),
                   high,
                   low,
                   {input.spec().denominator},
                   {{body, job.colliderTriangles.at(0)}}};
    PoseFit raw;
    auto goal = fitting::solveTarget(s, settings, raw, {});
    auto start = Clock::now();
    auto result = fitPose(s, settings);
    if (!result.accepted()) throw std::runtime_error("Default error budget exceeded");
    if (argc >= 10)
    {
        refinement::Control options{std::stod(argv[7]), std::stoi(argv[8]), .001 * std::stod(argv[9]),
                                    std::stoi(argv[6]), argc == 11 && std::stoi(argv[10]) == 1};
        if (!(options.radius > 0 && options.radius <= .0018) || options.steps < 1 || options.steps > 500 ||
            !(options.penalty >= 0 && options.penalty <= 10.) ||
            (options.power != 0 && (options.power < 2 || options.power > 6)))
            throw std::runtime_error("Invalid refinement options");
        const auto path = fs::path(argv[2]).parent_path() / "refinement.csv";
        if (fs::exists(path)) throw std::runtime_error("Existing refinement output");
        std::ofstream trace(path);
        trace << std::setprecision(14);
        result.positions =
            refinement::improve(s, settings.guard, goal, result.positions, options, result, trace);
        result.after = fitting::evaluate(s, result.positions, {});
        if (result.after.p95 > settings.maximumP95) throw std::runtime_error("Trial exceeds error budget");
    }
    auto elapsed = std::chrono::duration<double>(Clock::now() - start).count();
    std::ofstream file(argv[2], std::ios::binary);
    write(file, goal);
    write(file, result.positions);
    file.close();
    if (!file) throw std::runtime_error("Fit output failure");
    std::cout << "seconds,iterations,residual,steps,body,self,area,budget,raw,rms,p95,maximum,cost\n"
              << std::setprecision(15) << elapsed << ',' << result.iterations << ','
              << result.relativeResidual << ',' << result.steps << ','
              << result.final.obstacles.at(0).distance << ',' << result.final.self.distance << ','
              << result.final.minimumProjectedArea << ',' << result.final.movement << ','
              << result.unconstrained.p95 << ',' << result.after.rms << ',' << result.after.p95 << ','
              << result.after.maximum << ',' << result.cost << '\n';
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
