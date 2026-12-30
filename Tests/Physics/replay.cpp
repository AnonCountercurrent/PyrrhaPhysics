// Run one previously captured physical input into a new, non-publishable folder.
#include "solve.h"

#include <fstream>
#include <iostream>
#include <iomanip>
#include <stdexcept>

int wmain(int argc, wchar_t** argv)
{
    using namespace pyrrha;
    if(argc < 7 || argc > 10) return 1;
    try
    {
        const auto job = loadJob(fs::absolute(argv[2]));
        const auto root = fs::absolute(argv[3]);
        if(!fs::create_directories(root)) throw std::runtime_error("Existing output directory");
        auto experiment = backend::settings(job);
        experiment.velocityTolerance = std::stod(argv[4]);
        experiment.linearTolerance = std::stod(argv[5]);
        experiment.minimumIterations = std::stoi(argv[6]);
        const std::wstring method = argc >= 8 ? argv[7] : L"diag";
        if(method == L"mas") experiment.preconditioner = Preconditioner::mas;
        else if(method == L"diag") experiment.preconditioner = Preconditioner::diagonal;
        else throw std::invalid_argument("Use diag or mas");
        if(argc >= 9)
        {
            const std::wstring start = argv[8];
            if(start == L"predict") experiment.velocityPrediction = true;
            else if(start == L"cold") experiment.velocityPrediction = false;
            else throw std::invalid_argument("Use cold or predict");
        }
        if(argc == 10) experiment.maximumIterations = std::stoi(argv[9]);
        std::ofstream poses(root / "poses.bin", std::ios::binary);
        poses.exceptions(std::ios::failbit | std::ios::badbit);
        std::uint64_t count = 0;
        auto timing = backend::solve(job, fs::absolute(argv[1]), root, experiment,
            [&](const Positions& xyz, const std::vector<ContactFrame>&) {
                if(xyz.size() != job.spec.vertices*3) throw std::runtime_error("Wrong vertex count");
                poses.write(reinterpret_cast<const char*>(xyz.data()), job.spec.frameBytes());
                ++count;
            }, {});
        poses.close();
        std::ofstream times(root/"timings.csv");
        times.exceptions(std::ios::badbit | std::ios::failbit);
        times << "preflight,setup,advance,checks,linear_iterations,line_search_trials\n" << std::setprecision(10)
              << timing.preflight << ',' << timing.engine.setup << ','
              << timing.engine.advance << ',' << timing.checks << ','
              << timing.engine.linearIterations << ',' << timing.engine.lineSearchTrials << '\n';
        times.close();
        if(count != job.spec.frames()) throw std::runtime_error("Wrong frame count");
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
