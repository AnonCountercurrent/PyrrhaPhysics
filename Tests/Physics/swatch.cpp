#include "simulate.h"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

using namespace pyrrha;

namespace
{
physics::Sheet swatch(int width, int depth)
{
    physics::Sheet sheet;
    for(int z = 0; z < depth; ++z)
        for(int x = 0; x < width; ++x)
        {
            sheet.rest.insert(sheet.rest.end(), {static_cast<float>(0.02 * x), 0.3f,
                                                 static_cast<float>(0.02 * z)});
            if(z == 0 || x == 0) continue;
            const auto corner = static_cast<std::uint32_t>(z * width + x);
            const auto left = corner - 1, back = corner - width;
            sheet.triangles.insert(sheet.triangles.end(), {back - 1, left, back, corner, back, left});
        }
    sheet.fixed = {0, static_cast<std::uint32_t>(width - 1)};
    return sheet;
}
}

int wmain(int argc, wchar_t** argv)
{
    if(argc != 3 && argc != 4) return 1;
    const bool large = argc == 4;
    const std::wstring mode = large ? argv[3] : L"diagonal";
    if(mode != L"diagonal" && mode != L"mas" && mode != L"predict") return 1;
    try
    {
        const auto modules = fs::absolute(argv[1]);
        const auto root = fs::absolute(argv[2]);
        if(!fs::create_directories(root)) throw std::runtime_error("Use a new probe directory");
        // Exceed the split MAS threshold and leave both a partial partition
        // and a partial block of scalar DOFs. Pin one full row for the large case.
        const int width = large ? 183 : 17, depth = large ? 181 : 21, steps = large ? 8 : 36;
        auto sheet = swatch(width, depth);
        if(large)
            for(int x = 1; x < width - 1; ++x) sheet.fixed.push_back(x);
        physics::Environment env;
        if(large) env.linearTolerance = 1e-7;
        if(mode != L"diagonal") env.preconditioner = Preconditioner::mas;
        env.velocityPrediction = mode == L"predict";
        std::ofstream positions(root / "points.bin", std::ios::binary);
        positions.exceptions(std::ios::failbit | std::ios::badbit);
        auto file = std::ofstream(root / "steps.csv");
        file.exceptions(std::ios::failbit | std::ios::badbit);
        file << "step,iterations,seconds,fixed_error_m,center_drop_m,free_drop_m\n";
        double drop = 0, maxError = 0;
        int completed = 0;
        std::uint64_t iterations = 0;
        const auto timing = physics::simulate(modules, root / "engine", sheet, 1.0 / 120, steps,
            [&](const physics::Step& step, const Positions& points) {
                for(auto vertex : sheet.fixed)
                    for(unsigned axis = 0; axis < 3; ++axis)
                    {
                        auto i = vertex * 3 + axis;
                        maxError = std::max(maxError, std::abs(double(points[i]) - sheet.rest[i]));
                    }
                auto displacement = [&](int row) {
                    auto y = 3 * (row * width + width / 2) + 1;
                    return sheet.rest.at(y) - points.at(y);
                };
                drop = displacement(depth-1);
                file << step.index << ',' << step.iterations << ',' << std::setprecision(10)
                     << step.seconds << ',' << maxError << ',' << displacement(depth/2)
                     << ',' << drop << std::endl;
                positions.write(reinterpret_cast<const char*>(points.data()), points.size()*sizeof(float));
                iterations += step.iterations;
                completed = step.index;
            }, {}, {}, {}, env);
        // Free fall moves more than the velocity threshold on steps 2..8.
        // Expect a swept trial on each, in addition to the Newton line searches.
        if(env.velocityPrediction && timing.lineSearchTrials < iterations + steps - 1)
            throw std::runtime_error("Missing velocity prediction trials");
        if(env.velocityPrediction && maxError != 0)
            throw std::runtime_error("Prediction moved a pinned vertex");
        if(completed != steps || drop < 0.01 || maxError > 1e-6)
            throw std::runtime_error("Physical acceptance failed. Inspect steps.csv.");
        std::cout << "CUDA sheet accepted: steps=" << completed << " fixed_error_m=" << maxError
                  << " linear_iterations=" << timing.linearIterations << " free_drop_m=" << drop << '\n';
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
