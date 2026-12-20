#include "compute.h"
#include "fit_io.h"

#include <pyrrha/version.h>
#include <iostream>
#include <string_view>

namespace
{
using namespace pyrrha;
using namespace pyrrha::fit;
struct Cancelled
{
};

void emit(const Json& doc)
{
    std::cout << doc.dump(-1, ' ', true, Json::error_handler_t::replace) << std::endl;
}

std::string hex(const wchar_t* arg, std::size_t n)
{
    auto s = fs::path(arg).u8string();
    if (!fitFiles::hex(s, n)) throw std::invalid_argument("Expected lowercase hexadecimal identifier");
    return s;
}

int execute(int argc, wchar_t** argv)
{
    auto match = [&](int i, std::wstring_view name) { return i < argc && name == argv[i]; };
    if (argc == 2 && match(1, L"--version"))
    {
        std::cout << "PyrrhaFitWorker " << version() << '\n';
        return 0;
    }
    if (argc == 8 && match(1, L"inspect-clip") && match(2, L"--project") && match(4, L"--id") &&
        match(6, L"--manifest"))
    {
        emit(inspectClip(fs::canonical(argv[3]), hex(argv[5], 32), hex(argv[7], 64)));
        return 0;
    }
    Task task;
    const bool clip = match(1, L"fit-clip") || match(1, L"verify-clip");
    const bool scoped = argc == 12 && match(1, L"verify-clip") && match(10, L"--request");
    if ((argc == 10 || scoped) && match(1, clip ? L"verify-clip" : L"verify") && match(8, L"--manifest"))
        task.verifyHash = hex(argv[9], 64);
    else if (argc != 8 || !match(1, clip ? L"fit-clip" : L"fit"))
        throw std::invalid_argument("Use fit, fit-clip, verify or verify-clip --input snapshot.json "
                                    "--expect SHA --id ID [--manifest SHA]");
    if (!match(2, L"--input") || !match(4, L"--expect") || !match(6, L"--id"))
        throw std::invalid_argument("Invalid fit options");
    task.expected = hex(argv[5], 64);
    task.id = hex(argv[7], 32);
    auto path = fs::absolute(argv[3]).lexically_normal();
    auto folder = path.parent_path();
    auto root = folder.parent_path().parent_path().parent_path().parent_path();
    const auto id = folder.filename().u8string();
    if (!fitFiles::hex(id, 32) || path != root / "data/pyrrha/bakes" / id / "snapshot.json")
        throw std::invalid_argument("Expected a project bake snapshot");
    task.project = fs::canonical(root);
    task.snapshot = task.project / "data/pyrrha/bakes" / id / "snapshot.json";
    const auto requestId = scoped ? hex(argv[11], 32) : task.id;
    const auto marker = task.snapshot.parent_path() / ("cancel-fit-" + requestId + ".request");
    auto check = [&] {
        if (fs::exists(marker)) throw Cancelled{};
    };
    check();
    auto data = task.verifyHash.empty() ? request(std::cin, clip) : Json(nullptr);
    auto result = clip ? runClip(task, data, emit, check)
                       : run(task, data, [](const char* phase) { emit({{"phase", phase}}); }, check);
    result["phase"] = "complete";
    emit(result);
    return 0;
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        return execute(argc, argv);
    }
    catch (const Cancelled&)
    {
        emit({{"phase", "cancelled"}});
        return 2;
    }
    catch (const std::exception& e)
    {
        emit({{"phase", "failed"}, {"message", e.what()}});
        std::cerr << e.what() << '\n';
        return 1;
    }
}
