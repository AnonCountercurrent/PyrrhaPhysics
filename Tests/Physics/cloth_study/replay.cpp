// Replay an immutable physical capture. These traces deliberately lack a
// result manifest and cannot be attached as a production cache.
#include "solve.h"
#include "contact_observer.h"
#include <optional>
#include <nlohmann/json.hpp>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace
{
using namespace pyrrha;

double positive(const wchar_t* str)
{
    const std::wstring text(str);
    std::size_t used{};
    double x = std::stod(text, &used);
    if(used != text.size() || !std::isfinite(x) || x <= 0.)
        throw std::invalid_argument("Use a positive finite number.");
    return x;
}

class Observations final : public physics::ContactObserver
{
    std::ofstream coordinates, features;
public:
    double worstImbalance = 0.;
    explicit Observations(const fs::path& root)
        : coordinates(root/"coordinates64.bin",std::ios::binary),
          features(root/"features.bin",std::ios::binary)
    {
        coordinates.exceptions(std::ios::badbit | std::ios::failbit);
        features.exceptions(std::ios::badbit | std::ios::failbit);
    }
    void accepted(int, int, std::span<const Eigen::Vector3d> points) override
    {
        for(const auto& v : points)
            coordinates.write(reinterpret_cast<const char*>(v.data()),3*sizeof(double));
    }
    void assembled(int step, char kind, int primitive, const std::array<int,4>& ids,
                   const Eigen::Vector3d& force, const Eigen::Vector3d& reaction) override
    {
        worstImbalance = std::max(worstImbalance, (force+reaction).norm());
        const std::int32_t row[] = {step, kind, primitive, ids[0], ids[1], ids[2], ids[3]};
        features.write(reinterpret_cast<const char*>(row),sizeof(row));
        features.write(reinterpret_cast<const char*>(force.data()),3*sizeof(double));
    }
    void finish()
    {
        coordinates.close();
        features.close();
    }
};

class Trace
{
    std::ofstream samples;
    int next = 0;
    bool detailed;
    int stride;
    void write(const Positions& p)
    {
        samples.write(reinterpret_cast<const char*>(p.data()), p.size()*sizeof(float));
    }
public:
    Trace(const fs::path& root, bool full, int substeps)
        : samples(root/"accepted.bin", std::ios::binary), detailed(full),
          stride(full ? 1 : substeps)
    {
        samples.exceptions(std::ios::failbit | std::ios::badbit);
    }
    void push(int step, const Positions& points, const std::vector<ContactFrame>& bodies)
    {
        if(step != next) throw std::logic_error("Out-of-order geometry");
        write(points);
        if(detailed)
            for(const auto& body : bodies)
            {
                write(body.target);
                write(body.observed);
            }
        next += stride;
    }
    void finish(int last)
    {
        if(next != last+stride) throw std::logic_error("Incomplete geometry");
        samples.close();
    }
};
}

int wmain(int argc, wchar_t** argv)
{
    using namespace pyrrha;
    try
    {
        if(argc != 8 && argc != 9)
            throw std::invalid_argument("MODULES JOB NEW_DIR frames|steps|loads EPS|job TOL|strict|job predict|cold|job [KAPPA]");
        const auto job = loadJob(fs::absolute(argv[2]));
        auto env = backend::settings(job);
        const auto& p = *job.spec.physics;
        int last = static_cast<int>((job.spec.frames()-1)*p.substeps);
        const std::wstring mode(argv[4]), prediction(argv[7]);
        if(mode != L"steps" && mode != L"frames" && mode != L"loads")
            throw std::invalid_argument("Unknown trace mode");
        if(std::wstring(argv[5]) != L"job") env.frictionVelocity = positive(argv[5]);
        const std::wstring convergence(argv[6]);
        if(convergence == L"strict")
        {
            env.velocityTolerance = strictVelocityTolerance;
            env.maximumIterations = extendedNewtonLimit;
        }
        else if(convergence != L"job") env.velocityTolerance = positive(argv[6]);
        if(argc == 9) env.contactResistance = positive(argv[8]);
        if(prediction == L"predict") env.velocityPrediction = true;
        else if(prediction == L"cold") env.velocityPrediction = false;
        else if(prediction != L"job") throw std::invalid_argument("Unknown predictor");
        if(mode == L"loads")
        {
            // A distinct friction pair can use a separate material block
            // even when both panels have the same mass per unit area.
            if(p.secondMaterial && p.secondMaterial->arealDensity != p.arealDensity)
                throw std::invalid_argument("Startup load summary requires uniform areal density");
            env.recordStartSteps = last;
        }
        const auto root = fs::absolute(argv[3]);
        if(!fs::create_directories(root)) throw std::runtime_error("Use a new output directory");
        const bool all = mode != L"frames";
        std::optional<Observations> observations;
        if(mode == L"loads")
        {
            observations.emplace(root);
            env.contactObserver = &*observations;
        }
        Trace trace(root, all, p.substeps);
        int frame = 0;
        backend::Intermediate between;
        if(all)
            between = [&](int i, const auto& x, const auto& bodies) {
                trace.push(i, x, bodies);
            };
        auto result = backend::solve(job, fs::absolute(argv[1]), root, env,
            [&](const auto& x, const auto& bodies) {
                trace.push(frame*p.substeps, x, bodies);
                ++frame;
            }, {}, between);
        trace.finish(last);
        if(observations) observations->finish();
        nlohmann::json record{
            {"inputHash", job.inputHash}, {"substeps", p.substeps}, {"steps", last},
            {"requestedResistance", env.contactResistance},
            {"traceAll", all}, {"recordStartSteps", env.recordStartSteps},
            {"frictionVelocity", env.frictionVelocity}, {"velocityTolerance", env.velocityTolerance},
            {"velocityPrediction", env.velocityPrediction}, {"newtonLimit", env.maximumIterations},
            {"advanceS", result.engine.advance}, {"elapsedS", result.elapsed},
            {"linear", result.engine.linearIterations}, {"newton", result.newton},
            {"peakNewton", result.peakNewtonIterations}, {"lineSearch", result.engine.lineSearchTrials}};
        if(observations) record["peakPairImbalanceN"] = observations->worstImbalance;
        record["minimumIterations"] = env.minimumIterations;
        record["linearTolerance"] = env.linearTolerance;
        record["animatedColliderStrainRate"] = env.animatedColliderStrainRate;
        std::ofstream report(root/"study.json");
        report.exceptions(std::ios::badbit | std::ios::failbit);
        report << record.dump(2) << '\n';
        report.close();
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
