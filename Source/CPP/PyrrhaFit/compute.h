#pragma once
#include <pyrrha/bake_job.h>
#include <pyrrha/pose_fit.h>
#include <nlohmann/json.hpp>

namespace pyrrha::fit
{
using Json = nlohmann::json;

struct Task
{
    fs::path project, snapshot;
    std::string expected, id, verifyHash;
};

using Progress = std::function<void(const char*)>;
using ClipProgress = std::function<void(const Json&)>;
struct FrameFit
{
    Json report, targets;
    std::string sourceHash;
    Positions original, fitted;
    bool accepted() const { return !fitted.empty(); }
};

class Prepared
{
    struct Inputs;
    std::unique_ptr<Inputs> data;

  public:
    Prepared(const Task& task, const Checkpoint& check, const Progress& progress);
    ~Prepared();
    std::size_t index(int frame) const;
    unsigned parallelism(std::size_t frames) const;
    const Job& job() const;
    const BakeLayout& layout() const;
    Json describe(const std::string& format, const Task& task, const Json& request,
                  const PoseSettings& settings) const;
    FrameFit fit(std::size_t index, const PoseSettings& settings, const Checkpoint& check) const;
};

Json request(std::istream& input, bool clip);
Json inspectClip(const fs::path& project, const std::string& id, const std::string& hash);
Json runClip(const Task& task, const Json& options, const ClipProgress& progress, const Checkpoint& check);
Json run(const Task& task, const Json& options, const Progress& progress, const Checkpoint& check);
}
