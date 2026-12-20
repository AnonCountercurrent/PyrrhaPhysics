#include "mix.h"
#include "motion_bake.h"

#include <pyrrha/version.h>
#include <iostream>
#include <string_view>

namespace
{
using namespace pyrrha;
using namespace pyrrha::bake;

struct Cancelled
{
};

void emit(const Json& doc)
{
    std::cout << doc.dump(-1, ' ', true, Json::error_handler_t::replace) << std::endl;
}

std::string hex(const wchar_t* arg, std::size_t n)
{
    auto value = fs::path(arg).u8string();
    if (value.size() != n || value.find_first_not_of("0123456789abcdef") != std::string::npos)
        throw std::invalid_argument("Expected a lowercase hexadecimal identifier");
    return value;
}

int start(int argc, wchar_t** argv)
{
    if (argc == 2 && std::wstring_view(argv[1]) == L"--version")
    {
        std::cout << "PyrrhaBakeWorker " << version() << '\n';
        return 0;
    }
    Request request;
    std::string token;
    if (argc >= 3 && std::wstring_view(argv[argc - 2]) == L"--request")
    {
        token = hex(argv[argc - 1], 32);
        argc -= 2;
    }
    auto match = [&](int i, std::wstring_view word) { return i < argc && word == argv[i]; };
    auto progress = [](const char* phase, std::size_t completed, std::size_t total, int frame) {
        emit({{"phase", phase}, {"completed", completed}, {"total", total}, {"frame", frame}});
    };
    if (match(1, L"inspect-motion-index"))
    {
        if (argc != 8 || !token.empty() || !match(2, L"--project") || !match(4, L"--id") ||
            !match(6, L"--batch"))
            throw std::invalid_argument("Expected --project ROOT --id ID --batch SHA");
        emit(motionIndex(fs::canonical(argv[3]), hex(argv[5], 32), hex(argv[7], 64)));
        return 0;
    }
    const bool checkMotion = match(1, L"inspect-motion");
    const bool renderMotion = match(1, L"render-motion");
    const bool verifyMotion = match(1, L"verify-motion");
    if (checkMotion || renderMotion || verifyMotion)
    {
        const bool seams = !verifyMotion && match(argc - 1, L"--seam-padding");
        if (seams) --argc;
        if (argc != (checkMotion ? 8 : 12) || !match(2, L"--project") || !match(4, L"--receiver") ||
            !match(6, L"--expect") ||
            (!checkMotion && (!match(8, L"--id") || !match(10, renderMotion ? L"--review" : L"--batch"))))
            throw std::invalid_argument("Expected --project ROOT --receiver ID --expect SHA and for output "
                                        "--id ID with --review SHA or --batch SHA");
        MotionRequest motion;
        motion.operation = checkMotion    ? Operation::inspect
                           : renderMotion ? Operation::render
                                          : Operation::verify;
        motion.seamPadding = seams;
        motion.project = fs::canonical(argv[3]);
        motion.receiver = hex(argv[5], 32);
        motion.expected = hex(argv[7], 64);
        if (!checkMotion)
        {
            motion.id = hex(argv[9], 32);
            motion.proof = hex(argv[11], 64);
        }
        const auto marker = motion.project / "data/pyrrha/clipReceivers" / motion.receiver /
                            (token.empty() ? "cancel.request" : "cancel-" + token + ".request");
        auto response = runMotion(motion, progress, [&] {
            if (fs::exists(marker)) throw Cancelled{};
        });
        response["phase"] = "complete";
        emit(response);
        return 0;
    }
    if (match(1, L"mix-atlas") || match(1, L"verify-mix"))
    {
        if (argc != 8 || !match(2, L"--input") || !match(4, L"--expect") || !match(6, L"--atlas"))
            throw std::invalid_argument("Expected --input FILE --expect SHA --atlas atlas.json");
        const auto file = fs::absolute(argv[3]);
        const auto marker =
            file.parent_path() / (token.empty() ? "cancel.request" : "cancel-" + token + ".request");
        auto response =
            runMix(match(1, L"verify-mix"), file, hex(argv[5], 64), fs::absolute(argv[7]), progress, [&] {
                if (fs::exists(marker)) throw Cancelled{};
            });
        response["phase"] = "complete";
        emit(response);
        return 0;
    }
    const bool inspect = match(1, L"inspect-atlas"), publish = match(1, L"publish-atlas"),
               verify = match(1, L"verify-atlas");
    if (inspect || publish || verify)
    {
        if (argc != (publish ? 8 : 6) || !match(2, L"--input") || !match(4, L"--expect") ||
            (publish && !match(6, L"--review")))
            throw std::invalid_argument(
                "Expected --input FILE --expect SHA and --review SHA for publication");
        const auto file = fs::absolute(argv[3]);
        const auto expected = hex(argv[5], 64);
        const auto marker =
            file.parent_path() / (token.empty() ? "cancel.request" : "cancel-" + token + ".request");
        const auto cancel = [&] {
            if (fs::exists(marker)) throw Cancelled{};
        };
        Json response;
        if (publish)
            response = publishAtlas(file, expected, hex(argv[7], 64), progress, cancel);
        else if (verify)
            response = verifyAtlas(file, expected, progress, cancel);
        else
        {
            auto result = inspectAtlas(file, expected, progress, cancel);
            response = {{"report", std::move(result.report)}, {"reviewSha256", result.hash}};
        }
        response["phase"] = "complete";
        emit(response);
        return 0;
    }
    if (argc == 4 && match(1, L"inspect"))
        request.operation = Operation::inspect;
    else if (argc == 8 && match(4, L"--expect"))
    {
        request.expected = hex(argv[5], 64);
        if (match(1, L"render") && match(6, L"--review"))
        {
            request.operation = Operation::render;
            request.review = hex(argv[7], 64);
        }
        else if (match(1, L"verify") && match(6, L"--batch"))
        {
            request.operation = Operation::verify;
            request.batch = hex(argv[7], 64);
        }
    }
    else
        throw std::invalid_argument("Use inspect --input FILE | render --input FILE --expect SHA --review "
                                    "SHA | verify --input FILE --expect SHA --batch SHA");
    if (!match(2, L"--input") || (argc == 8 && request.operation == Operation::inspect))
        throw std::invalid_argument("Invalid bake options");
    request.input = fs::absolute(argv[3]);
    if (request.input.filename() != "snapshot.json") throw std::invalid_argument("Expected snapshot.json");
    auto marker =
        request.input.parent_path() / (token.empty() ? "cancel.request" : "cancel-" + token + ".request");
    auto result = run(request, progress, [&] {
        if (fs::exists(marker)) throw Cancelled{};
    });
    result["phase"] = "complete";
    emit(result);
    return 0;
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        return start(argc, argv);
    }
    catch (const Cancelled&)
    {
        emit({{"phase", "cancelled"}});
        return 2;
    }
    catch (const std::exception& error)
    {
        emit({{"phase", "failed"}, {"message", error.what()}});
        std::cerr << error.what() << '\n';
        return 1;
    }
}
