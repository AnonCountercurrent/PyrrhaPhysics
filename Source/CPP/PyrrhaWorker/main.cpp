#include "task.h"
#include <pyrrha/version.h>

#include <string_view>

namespace
{
using namespace pyrrha;

using namespace pyrrha::worker;

void runOne(Task& task, bool recordSubsteps)
{
    auto cancel = [&] { task.check(); };
    auto job = loadJob(task.directory / "job.json", cancel);
    task.total = job.spec.frames();
    task.log.line(job.spec.backend + " " + job.spec.jobId);
    task.initialize();
    Output output(job, recordSubsteps);
    backend::Intermediate between;
    if (recordSubsteps)
        between = [&](int step, const Positions& points, const std::vector<ContactFrame>&) {
            task.check();
            output.intermediate(step, points);
        };
    task.report("processing");
    task.compute(
        job,
        [&](const Positions& points, const std::vector<ContactFrame>& bodies) {
            task.check();
            output.append(points, bodies);
            task.frame();
        },
        cancel, between);
    task.report("verifying");
    output.finish(backend::version(), cancel);
#ifdef PYRRHA_UIPC_VERSION
    task.summarize(job);
#endif
}

int run(const fs::path& manifest, bool layers, bool recordSubsteps)
{
    const auto directory = manifest.parent_path();
#ifdef PYRRHA_UIPC_VERSION
    if (layers)
        checkLayerDirectory(manifest);
    else
#endif
        if (manifest.filename() != "job.json" || !fs::is_regular_file(manifest) ||
            fs::exists(directory / "result.json") ||
            (directory.filename() == "simulation" && fs::exists(directory.parent_path() / "pair.json")))
        throw std::runtime_error("Expected an unpublished job.json");
    Task task(directory);
    try
    {
        task.report("validating");
        task.check();
#ifdef PYRRHA_UIPC_VERSION
        if (layers)
            computeLayers(task, recordSubsteps);
        else
#endif
            runOne(task, recordSubsteps);
    }
    catch (const Cancelled&)
    {
        task.report("cancelled");
        return 2;
    }
    catch (const std::exception& e)
    {
        task.report("failed", e.what());
        std::cerr << e.what() << '\n';
        return 1;
    }
    // The manifest is authoritative even if the final status update fails.
    try
    {
        task.report("complete");
    }
    catch (const std::exception& e)
    {
        task.log.line(e.what());
    }
    return 0;
}
}

int wmain(int argc, wchar_t* argv[])
{
    try
    {
        if (argc == 2 && std::wstring_view(argv[1]) == L"--check")
        {
            std::cout << pyrrha::backend::check() << '\n';
            return 0;
        }
        if (argc == 2 && std::wstring_view(argv[1]) == L"--version")
        {
            std::cout << pyrrha::backend::workerName() << " " << pyrrha::version() << '\n';
            return 0;
        }
        bool record = false;
#ifdef PYRRHA_UIPC_VERSION
        record = argc == 5 && std::wstring_view(argv[4]) == L"--record-substeps";
#endif
        if ((argc == 4 || record) && std::wstring_view(argv[2]) == L"--job")
        {
            if (std::wstring_view(argv[1]) == L"run")
                return run(std::filesystem::absolute(argv[3]), false, record);
#ifdef PYRRHA_UIPC_VERSION
            if (std::wstring_view(argv[1]) == L"layers")
                return run(std::filesystem::absolute(argv[3]), true, record);
#endif
        }
#ifdef PYRRHA_UIPC_VERSION
        std::cerr << "Optional CUDA output for run or layers: --record-substeps\n";
        std::cerr << "Joint simulation: " << pyrrha::backend::workerName()
                  << " layers --job <path/to/pair.json>\n";
#endif
        std::cerr << "Usage: " << pyrrha::backend::workerName()
                  << " --version | --check | run --job <path/to/job.json>\n";
    }
    catch (const std::exception& e)
    {
        std::cerr << e.what() << '\n';
    }
    return 1;
}
