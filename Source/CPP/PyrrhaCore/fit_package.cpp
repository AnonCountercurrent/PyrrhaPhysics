#include "fit_io.h"
#include "fit_spec.h"
#include "digest.h"

#include <nlohmann/json.hpp>
#include <windows.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <system_error>

namespace pyrrha::fitFiles
{
namespace
{
using Json = nlohmann::json;
void require(bool ok, const char* reason)
{
    if (!ok) throw std::runtime_error(reason);
}

void write(const fs::path& path, const void* data, std::size_t bytes)
{
    std::ofstream out(path, std::ios::binary);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out.write(static_cast<const char*>(data), bytes);
    out.close();
}

void write(const fs::path& path, const std::string& data)
{
    write(path, data.data(), data.size());
}

int number(const Json& v, int lo, int hi)
{
    require(v.is_number_integer() && v.get<double>() >= lo && v.get<double>() <= hi,
            "Out-of-range fit metadata integer");
    return v.get<int>();
}

std::string hash(const Json& v, std::size_t n = 64)
{
    auto value = v.get<std::string>();
    require(hex(value, n), "Invalid fit hash or identifier");
    return value;
}

Positions points(const fs::path& path, std::size_t count, const Json& expected)
{
    regular(path, false);
    Positions values(count * 3);
    const auto n = values.size() * sizeof(float);
    require(fs::file_size(path) == n, "Invalid fit array size");
    std::ifstream file(path, std::ios::binary);
    file.read(reinterpret_cast<char*>(values.data()), n);
    require(file && file.peek() == EOF && digest(values) == hash(expected), "Fit points changed");
    for (float x : values)
        require(std::isfinite(x), "Non-finite fit point");
    return values;
}

fs::path directory(const fs::path& project, bool create)
{
    auto dir = fs::canonical(project);
    for (auto name : {"data", "pyrrha", "fits"})
    {
        dir /= name;
        if (create && !fs::exists(dir)) fs::create_directory(dir);
        regular(dir, true);
    }
    return dir;
}

}

void validateFitReport(const PoseSettings& options, const Json& report)
{
    require(report.is_object() && report.contains("refinement") == options.refine,
            "Inconsistent fit method or schema");
    if (!options.refine) return;
    const auto& detail = report.at("refinement");
    const auto& base = detail.at("baseline");
    const auto& after = report.at("after");
    const int n = number(detail.at("attemptedSteps"), 0, 40);
    const int used = number(detail.at("selectedStep"), 0, n);
    const auto expected = used ? "refined" : n ? "baseline-error" : "baseline-stationary";
    require(detail.at("decision") == expected, "Inconsistent refinement decision");
    if (!used)
        require(after == base && report.at("final") == detail.at("limits"),
                "Inconsistent refinement fallback");
    else
        require(after.at("rmsMm").get<double>() < base.at("rmsMm").get<double>() &&
                    after.at("p95Mm").get<double>() <= base.at("p95Mm").get<double>() &&
                    after.at("maximumMm").get<double>() <= base.at("maximumMm").get<double>(),
                "Invalid refinement selection");
}

namespace
{
FitPackage load(const fs::path& dir, const std::string& id, const std::string& expected)
{
    regular(dir, true);
    FitPackage out;
    out.metadata = read(dir / "fit.json", 128ull << 20);
    require(digest(out.metadata) == expected && read(dir / "fit.sha256", 65) == expected + "\n",
            "Fit receipt checksum mismatch");
    auto doc = Json::parse(out.metadata);
    require(doc.at("format") == "pyrrha.poseFit" && number(doc.at("version"), 1, 1) == 1 &&
                doc.at("id") == id && doc.at("units") == "m" && doc.at("space") == "world" &&
                doc.at("encoding") == "float32-le",
            "Invalid fit package identity");
    const auto options = fitSpec::settings(doc.at("request"));
    require(doc.at("method") == fitSpec::method(options), "Inconsistent fit method");
    fitSpec::validateReport(options, doc.at("report"));
    out.frame = number(doc.at("request").at("frame"), std::numeric_limits<int>::min(),
                       std::numeric_limits<int>::max());
    out.snapshotId = hash(doc.at("snapshotId"), 32);
    out.snapshotHash = hash(doc.at("snapshotSha256"));
    const auto& src = doc.at("source");
    const auto& dst = doc.at("receiver");
    out.jobId = src.at("jobId").get<std::string>();
    out.clothId = src.at("clothId").get<std::string>();
    out.cacheId = src.at("cacheId").get<std::string>();
    out.inputHash = hash(src.at("inputHash"));
    out.outputHash = hash(src.at("outputHash"));
    out.receiverId = dst.at("shapeId").get<std::string>();
    out.topologyHash = hash(dst.at("topologyHash"));
    require(dst.at("kind") == "mesh" && !out.receiverId.empty() && !out.jobId.empty() &&
                !out.clothId.empty() && !out.cacheId.empty(),
            "Missing fit source or receiver");
    const auto n = number(dst.at("vertices"), 3, 10000000);
    const auto& arrays = doc.at("arrays");
    if (doc.at("accepted").get<bool>())
    {
        require(arrays.at("bytesPerArray") == 12ull * n, "Incorrect fit point count");
        out.original = points(dir / "original.bin", n, arrays.at("originalSha256"));
        out.fitted = points(dir / "points.bin", n, arrays.at("fittedSha256"));
    }
    else
        require(arrays.is_null() && !fs::exists(dir / "points.bin") && !fs::exists(dir / "original.bin"),
                "Rejected fit contains point data");
    return out;
}
}

bool hex(const std::string& value, std::size_t size)
{
    return value.size() == size && value.find_first_not_of("0123456789abcdef") == std::string::npos;
}

std::string digest(const std::string& text)
{
    Digest d;
    d.update(text.data(), text.size());
    return d.finish();
}

std::string digest(const Positions& xyz)
{
    Digest d;
    d.update(xyz.data(), xyz.size() * sizeof(float));
    return d.finish();
}

void regular(const fs::path& path, bool directory)
{
    DWORD attrs = GetFileAttributesW(path.c_str());
    require(attrs != INVALID_FILE_ATTRIBUTES && !(attrs & FILE_ATTRIBUTE_REPARSE_POINT) &&
                (directory ? fs::is_directory(path) : fs::is_regular_file(path)),
            "Missing, redirected or invalid fit path");
}

std::string read(const fs::path& path, std::uintmax_t limit)
{
    regular(path, false);
    auto n = fs::file_size(path);
    require(n > 0 && n <= limit, "Invalid fit document size");
    std::ifstream in(path, std::ios::binary);
    std::string bytes(n, '\0');
    in.read(bytes.data(), n);
    require(in && in.peek() == EOF, "Cannot read complete fit document");
    return bytes;
}

std::string publish(const fs::path& root, const std::string& id, const std::string& metadata,
                    const Positions& original, const Positions& fitted, const Checkpoint& check)
{
    require(hex(id, 32), "Expected a fit identifier");
    auto base = directory(root, true);
    const auto destination = base / id, pending = base / (".partial-" + id);
    require(!fs::exists(destination) && fs::create_directory(pending), "Fit ID already used");
    auto sha = digest(metadata);
    try
    {
        if (!fitted.empty())
        {
            write(pending / "original.bin", original.data(), original.size() * sizeof(float));
            write(pending / "points.bin", fitted.data(), fitted.size() * sizeof(float));
        }
        write(pending / "fit.json", metadata);
        write(pending / "fit.sha256", sha + "\n");
        auto verified = load(pending, id, sha);
        require(verified.fitted == fitted && (fitted.empty() || verified.original == original),
                "Fit points failed verification");
        if (check) check();
        if (!MoveFileW(pending.c_str(), destination.c_str()))
            throw std::system_error(GetLastError(), std::system_category(), "Fit publication failed");
    }
    catch (...)
    {
        std::error_code ec;
        // Only files created in this request's private folder are candidates.
        for (auto name : {"original.bin", "points.bin", "fit.json", "fit.sha256"})
            fs::remove(pending / name, ec);
        fs::remove(pending, ec);
        throw;
    }
    return sha;
}
}

namespace pyrrha
{
void fitSpec::validateReport(const PoseSettings& options, const Json& report)
{
    fitFiles::validateFitReport(options, report);
}

std::string fitPointsDigest(const Positions& values)
{
    return fitFiles::digest(values);
}

FitPackage loadFitPackage(const fs::path& project, const std::string& id, const std::string& expected)
{
    if (!fitFiles::hex(id, 32) || !fitFiles::hex(expected, 64))
        throw std::invalid_argument("Expected fit identifier and manifest hash");
    return fitFiles::load(fitFiles::directory(project, false) / id, id, expected);
}
}
