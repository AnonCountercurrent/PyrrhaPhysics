#include "task.h"

#include "layer_request.h"
#include "layer_probe.h"

#include <algorithm>

namespace pyrrha::worker
{
namespace
{
using layer_io::direct;
using layer_io::request;

void require(bool condition, const std::string& reason)
{
    if (!condition) throw std::runtime_error(reason);
}

void ready(const fs::path& member)
{
    direct(member, true);
    direct(member / "job.json", false);
    direct(member / "input", true);
    for (const auto& entry : fs::directory_iterator(member))
    {
        auto name = entry.path().filename();
        require(name == "job.json" || name == "input",
                "Layer member has existing data or is already claimed: " + member.filename().u8string());
    }
    for (const auto& file : fs::directory_iterator(member / "input"))
        direct(file.path(), false);
}

void reserve(const LayerPair& pair, const std::string& group)
{
    // Same CREATE_NEW as an independent job. Claim in fixed job-id order.
    auto a = pair.inputs[0].directory, b = pair.inputs[1].directory;
    if (a > b) std::swap(a, b);
    ready(a);
    ready(b);
    Log first(a), second(b), simulation(pair.simulation.directory);
    for (auto* log : {&first, &second, &simulation})
        log->line(layer_io::claim(group));
}

std::string contactDetail(const LayerPair& pair, const Task& task, const std::string& error)
{
    const auto& folder = pair.simulation.directory;
    if (!fs::exists(folder / "contact-failure.bin")) return error;
    writeStatus(folder, "failed", task.completed, task.total, error);
    auto failure = readContactFailure(folder / "job.json");
    return layer_io::failureMessage(pair, failure, layer_io::rejectedGap(pair, failure), error);
}
}

void checkLayerDirectory(const fs::path& file)
{
    const auto group = file.parent_path();
    layer_io::checkRequestPath(file);
    for (const auto& entry : fs::directory_iterator(group))
    {
        const auto name = entry.path().filename();
        require(name == "pair.json" || name == "cancel.request" || name == "engine.log",
                "Layer group already attempted or contains unexpected files");
        direct(entry.path(), false);
    }
}

void computeLayers(Task& task, bool recordSubsteps)
{
    const auto& group = task.directory;
    const auto file = group / "pair.json";
    const auto doc = request(file);
    const auto& members = doc.at("members");
    const auto check = [&] { task.check(); };
    std::array<fs::path, 2> inputs;
    for (unsigned i = 0; i < 2; ++i)
    {
        const auto member = group.parent_path() / members[i].at("jobId").get<std::string>();
        ready(member);
        inputs[i] = member / "job.json";
    }
    auto pair = prepareLayers(inputs, group / "simulation", check);
    layer_io::validate(pair, doc);
    task.total = pair.simulation.spec.frames();
    task.log.line("layers " + pair.inputs[0].spec.jobId + " " + pair.inputs[1].spec.jobId);
    task.log.line("initial gap (m) " + std::to_string(pair.initial.distance) + ", faces " +
                  std::to_string(pair.initial.firstFace) + " " + std::to_string(pair.initial.secondFace));
    task.initialize();
    check();
    const auto mode = recordSubsteps ? LayerSampling::recordEveryStep : LayerSampling::everyStep;
    LayerOutput output(pair, mode,
                       [&] { reserve(pair, doc.at("groupId").get<std::string>()); });
    if (doc.contains("probe")) output.enableProbe(layer_io::probeOptions(doc.at("probe")));
    task.report("processing");
    try
    {
        task.compute(
            pair.simulation,
            [&](const Positions& points, const std::vector<ContactFrame>& bodies) {
                task.check();
                output.append(points, bodies);
                task.frame();
            },
            check,
            [&](int step, const Positions& points, const std::vector<ContactFrame>& bodies) {
                task.check();
                output.intermediate(step, points, bodies);
            });
    }
    catch (const std::exception& error)
    {
        std::string detail = error.what();
        try
        {
            detail = contactDetail(pair, task, detail);
        }
        catch (const std::exception& e)
        {
            task.log.line(e.what());
        }
        throw std::runtime_error(detail);
    }
    task.report("verifying");
    require(request(file) == doc, "Layer request changed during simulation");
    output.finish(backend::version(), check);
    task.summarize(pair.simulation, output.timing());
}
}
