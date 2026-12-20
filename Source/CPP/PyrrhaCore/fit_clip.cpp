#include "clip_io.h"
#include "fit_io.h"
#include "fit_spec.h"

#include <windows.h>
#include <cmath>
#include <fstream>

namespace pyrrha
{
namespace
{
using fitSpec::integer;
using fitSpec::Json;
using fitSpec::require;

std::string hash(const Json& v, std::size_t size = 64)
{
    const auto& s = v.get_ref<const std::string&>();
    require(fitFiles::hex(s, size), "Invalid fit clip digest or ID");
    return s;
}

std::string identifier(const Json& v)
{
    const auto& text = v.get_ref<const std::string&>();
    require(!text.empty() && text.size() <= 1024 && text.find('\0') == std::string::npos,
            "Missing or invalid fit clip identity");
    return text;
}

fs::path locate(const fs::path& project, const std::string& id)
{
    require(fitFiles::hex(id, 32), "Expected a fit clip ID");
    auto path = fs::canonical(project);
    for (auto entry : {"data", "pyrrha", "fitClips"})
    {
        path /= entry;
        fitFiles::regular(path, true);
    }
    return path / id;
}

struct Hashes
{
    std::string original, fitted;
};

Positions points(const fs::path& path, std::uint64_t index, std::size_t count, std::size_t vertices,
                 const std::string& stamp)
{
    fitFiles::regular(path, false);
    const auto bytes = vertices * 12ull;
    require(fs::file_size(path) == bytes * count, "Incorrect fit clip stream length");
    Positions result(vertices * 3);
    std::ifstream file(path, std::ios::binary);
    file.seekg(static_cast<std::streamoff>(index * bytes));
    file.read(reinterpret_cast<char*>(result.data()), static_cast<std::streamsize>(bytes));
    require(file && fitFiles::digest(result) == stamp, "Fit clip frame checksum mismatch");
    for (float v : result)
        require(std::isfinite(v), "Non-finite fit clip coordinates");
    return result;
}

void readIdentity(FitClipInfo& out, const Json& doc)
{
    out.id = hash(doc.at("id"), 32);
    out.snapshotId = hash(doc.at("snapshotId"), 32);
    out.snapshotHash = hash(doc.at("snapshotSha256"));
    const auto& source = doc.at("source");
    const auto& receiver = doc.at("receiver");
    out.jobId = identifier(source.at("jobId"));
    out.clothId = identifier(source.at("clothId"));
    out.cacheId = identifier(source.at("cacheId"));
    out.inputHash = hash(source.at("inputHash"));
    out.outputHash = hash(source.at("outputHash"));
    hash(source.at("topologyHash"));
    identifier(source.at("shapeId"));
    out.receiverId = identifier(receiver.at("shapeId"));
    out.topologyHash = hash(receiver.at("topologyHash"));
    const int count = integer(receiver.at("vertices"));
    require(receiver.at("kind") == "mesh" && count >= 3 && count <= 10000000 &&
                integer(doc.at("denominator")) > 0,
            "Invalid fit clip mesh");
    out.vertices = count;
    out.fps = doc.at("fps").get<double>();
    require(std::isfinite(out.fps) && out.fps > 0, "Invalid fit clip rate");
    out.accepted = doc.at("accepted").get<bool>();
}

void checkBounds(const Json& doc, std::size_t targetCount, double gap, bool checked)
{
    const auto& targets = doc.at("targetLowerMm");
    const auto area = doc.at("minimumAreaRatio").get<double>();
    require(doc.size() == 3 && targets.is_array() && targets.size() == targetCount && area > 1.e-10 &&
                area <= 1.,
            "Invalid motion report or projected area");
    const auto distance = [&](const Json& v) {
        const double mm = v.get<double>();
        require(mm > 0 && mm <= gap * 1.25 * 1000 && (!checked || mm >= gap * 1000),
                "Invalid interval distance bound");
    };
    distance(doc.at("selfLowerMm"));
    for (const auto& item : targets)
        distance(item);
}

std::vector<std::string> readIntervals(FitClipInfo& out, const Json& doc, const std::vector<Hashes>& frames)
{
    const auto& recipe = doc.at("trajectory");
    const int steps = integer(recipe.at("substeps"));
    fitSpec::clipSize(frames.size(), out.vertices, steps);
    require(recipe == fitSpec::trajectory(steps), "Unknown fit trajectory method");
    out.substeps = steps;
    const auto& rows = doc.at("intervals");
    const auto& keys = doc.at("frames");
    const auto& bodies = keys.front().at("targets");
    const auto start =
        std::uint64_t(std::int64_t(out.first) - integer(doc.at("source").at("start"))) * steps;
    for (std::size_t i = 0; i < keys.size(); ++i)
    {
        const auto& targets = keys.at(i).at("targets");
        require(targets.size() == bodies.size(), "Changed target count in fit clip");
        for (std::size_t j = 0; j < bodies.size(); ++j)
        {
            const auto& entry = targets.at(j);
            require(entry.at("step") == start + i * steps, "Wrong motion target step");
            for (auto field : {"id", "topologyHash", "vertices", "faces"})
                require(entry.at(field) == bodies.at(j).at(field), "Changed motion target identity");
        }
    }
    if (!out.accepted)
    {
        require(rows.is_null(), "Rejected fit has motion evidence");
        return {};
    }
    require(rows.is_array() && rows.size() == (frames.size() - 1) * steps, "Incomplete fit intervals");
    std::vector<std::string> extra;
    for (std::size_t i = 0; i < rows.size(); ++i)
    {
        const auto& row = rows.at(i);
        const auto key = i / steps;
        const int sub = 1 + static_cast<int>(i % steps);
        require(row.size() == 13 && integer(row.at("index")) == i + 1 &&
                    row.at("step").is_number_unsigned() && row.at("step") == start + i + 1 &&
                    integer(row.at("frame")) == out.first + static_cast<int>(key) &&
                    integer(row.at("substep")) == sub,
                "Misordered fit interval");
        const auto& hashes = row.at("targetSha256");
        require(hashes.is_array() && hashes.size() == bodies.size(), "Wrong interval target count");
        for (std::size_t j = 0; j < hashes.size(); ++j)
        {
            auto stamp = hash(hashes.at(j));
            if (sub == steps)
                require(stamp == keys.at(key + 1).at("targets").at(j).at("targetSha256"),
                        "Wrong interval target digest");
        }
        checkBounds(row.at("linear"), bodies.size(), out.clearance, false);
        checkBounds(row.at("checked"), bodies.size(), out.clearance, true);
        const auto original = hash(row.at("originalSha256"));
        const auto fitted = hash(row.at("fittedSha256"));
        const auto changed = integer(row.at("changed")), vertex = integer(row.at("vertex")),
                   passes = integer(row.at("passes"));
        const auto mm = row.at("correctionMm").get<double>();
        require(changed >= 0 && changed <= out.vertices && vertex >= 0 && vertex < out.vertices &&
                    mm >= 0 && mm <= out.correction * 1000 && (changed == 0) == (mm == 0.) && passes >= 0 &&
                    passes <= 384,
                "Invalid substep correction");
        if (sub == steps)
            require(passes == 0 && changed == 0 && vertex == 0 && fitted == frames.at(key + 1).fitted &&
                        original == frames.at(key + 1).original,
                    "Wrong integer endpoint in fit motion");
        else
        {
            require(passes > 0, "Missing substep projection");
            extra.push_back(fitted);
        }
    }
    return extra;
}

std::vector<Hashes> readIndex(FitClipInfo& out, const Json& doc)
{
    const auto config = fitSpec::clipSettings(doc.at("request"));
    const auto& frames = doc.at("frames");
    out.first = config.first;
    out.last = config.last;
    out.clearance = config.pose.guard.clearance;
    out.correction = config.correction;
    require(integer(doc.at("version")) == (config.motion() ? 2 : 1) &&
                doc.at("sampling") ==
                    (config.motion() ? "checked-linear-substeps" : "independent-integer-frames") &&
                (config.motion() || (!doc.contains("trajectory") && !doc.contains("intervals"))),
            "Inconsistent fit clip version and sampling");
    const auto bytes = 12ull * out.vertices;
    require(out.first >= integer(doc.at("source").at("start")) &&
                out.last <= integer(doc.at("source").at("end")) && frames.is_array() &&
                frames.size() == config.count() && doc.at("method") == fitSpec::method(config.pose) &&
                integer(doc.at("bytesPerFrame")) == (out.accepted ? bytes : 0) &&
                2 * bytes * frames.size() <= (8ull << 30),
            "Inconsistent fit clip range, size or method");
    std::vector<Hashes> result;
    Json failed = nullptr;
    for (const auto& row : frames)
    {
        int frame = integer(row.at("frame"));
        require(frame == out.first + static_cast<int>(result.size()), "Fit frame index out of sequence");
        const auto& report = row.at("report");
        fitSpec::validateReport(config.pose, report);
        const auto& targets = row.at("targets");
        require(targets.is_array() && report.at("final").at("targets").size() == targets.size(),
                "Wrong fit clip target count");
        for (const auto& target : targets)
        {
            identifier(target.at("id"));
            hash(target.at("topologyHash"));
            hash(target.at("targetSha256"));
            require(target.at("step").is_number_unsigned() && integer(target.at("vertices")) >= 3 &&
                        integer(target.at("faces")) > 0,
                    "Invalid fit clip target");
        }
        hash(row.at("sourceSha256"));
        bool ok = row.at("accepted").get<bool>();
        const auto p95 = report.at("after").at("p95Mm").get<double>();
        require(std::isfinite(p95) && p95 >= 0, "Invalid fit clip measurement");
        if (!ok && failed.is_null()) failed = frame;
        if (!ok) require(row.at("fittedSha256").is_null(), "Rejected fit claims fitted points");
        result.push_back(
            {hash(row.at("originalSha256")), ok ? hash(row.at("fittedSha256")) : std::string()});
    }
    require(doc.at("firstRejectedFrame") == failed && failed.is_null() == out.accepted,
            "Inconsistent fit clip acceptance");
    return result;
}
}

struct FitClip::State
{
    fs::path path;
    FitClipInfo info;
    std::string bytes;
    std::vector<Hashes> index;
    std::vector<std::string> extra;
};

FitClip::FitClip(const fs::path& project, const std::string& id, const std::string& expected)
    : FitClip(locate(project, id), id, expected, false)
{
}

FitClip::FitClip(const fs::path& folder, const std::string& id, const std::string& expected, bool staged)
    : state(std::make_unique<State>())
{
    require(fitFiles::hex(id, 32) && fitFiles::hex(expected, 64) &&
                folder.filename().u8string() == (staged ? ".partial-" + id : id),
            "Invalid fit clip path or checksum");
    fitFiles::regular(folder, true);
    auto& s = *state;
    s.path = folder;
    s.bytes = fitFiles::read(folder / "clip.json", 32ull << 20);
    require(fitFiles::digest(s.bytes) == expected &&
                fitFiles::read(folder / "clip.sha256", 65) == expected + "\n",
            "Fit clip manifest checksum mismatch");
    const auto doc = Json::parse(s.bytes, [](int depth, Json::parse_event_t, Json&) {
        require(depth <= 12, "Fit clip document nesting too deep");
        return true;
    });
    require(doc.at("format") == "pyrrha.fitClip" && doc.at("id") == id && doc.at("units") == "m" &&
                doc.at("space") == "world" && doc.at("encoding") == "float32-le" &&
                doc.dump() + "\n" == s.bytes,
            "Invalid fit clip identity or encoding");
    readIdentity(s.info, doc);
    s.index = readIndex(s.info, doc);
    if (s.info.correction > 0) s.extra = readIntervals(s.info, doc, s.index);
    if (!s.extra.empty())
    {
        fitFiles::regular(folder / "substeps.bin", false);
        require(fs::file_size(folder / "substeps.bin") == s.extra.size() * 12ull * s.info.vertices,
                "Fit substep stream size mismatch");
    }
    for (auto name : {"original.bin", "points.bin"})
    {
        if (s.info.accepted)
        {
            fitFiles::regular(folder / name, false);
            require(fs::file_size(folder / name) == s.index.size() * 12ull * s.info.vertices,
                    "Fit clip stream size mismatch");
        }
        else
            require(!fs::exists(folder / name), "Rejected fit clip contains points");
    }
    for (const auto& entry : fs::directory_iterator(folder))
    {
        const auto name = entry.path().filename();
        require(name == "clip.json" || name == "clip.sha256" ||
                    (s.info.accepted && (name == "original.bin" || name == "points.bin")) ||
                    (!s.extra.empty() && name == "substeps.bin"),
                "Unexpected file in fit clip");
    }
}

FitClip::~FitClip() = default;
const FitClipInfo& FitClip::info() const
{
    return state->info;
}
const std::string& FitClip::metadata() const
{
    return state->bytes;
}

FitSample FitClip::sample(int frame) const
{
    const auto& s = *state;
    const auto& m = s.info;
    require(m.accepted, "Rejected clip has no samples");
    require(frame >= m.first && frame <= m.last, "Frame outside fitted range");
    const auto i = static_cast<std::size_t>(std::int64_t(frame) - m.first);
    fitFiles::regular(s.path, true);
    const auto& entry = s.index.at(i);
    return {frame, points(s.path / "original.bin", i, s.index.size(), m.vertices, entry.original),
            points(s.path / "points.bin", i, s.index.size(), m.vertices, entry.fitted)};
}

Positions FitClip::knot(std::size_t index) const
{
    const auto& s = *state;
    const auto& m = s.info;
    require(m.motion() && index <= (s.index.size() - 1) * m.substeps, "Invalid checked motion sample");
    fitFiles::regular(s.path, true);
    const auto frame = index / m.substeps;
    if (index % m.substeps == 0)
        return points(s.path / "points.bin", frame, s.index.size(), m.vertices, s.index.at(frame).fitted);
    const auto i = index - frame - 1;
    return points(s.path / "substeps.bin", i, s.extra.size(), m.vertices, s.extra.at(i));
}

std::vector<double> FitClip::at(double frame) const
{
    const auto& m = state->info;
    require(m.motion() && std::isfinite(frame) && frame >= m.first && frame <= m.last,
            "Time outside checked fit motion");
    const double position = (frame - m.first) * m.substeps;
    const auto index = static_cast<std::size_t>(position);
    const auto a = knot(index);
    std::vector<double> result(a.begin(), a.end());
    const double t = position - index;
    if (t > 0)
    {
        const auto b = knot(index + 1);
        for (std::size_t i = 0; i < result.size(); ++i)
            result[i] = (1. - t) * result[i] + t * b[i];
    }
    return result;
}

void FitClip::verifySamples(const Checkpoint& check) const
{
    const auto& m = state->info;
    require(m.accepted, "Rejected clip has no samples");
    for (std::size_t i = 0; i < state->index.size(); ++i)
    {
        if (check) check();
        sample(m.first + static_cast<int>(i));
        if (i + 1 == state->index.size()) break;
        for (int j = 1; j < m.substeps; ++j)
        {
            if (check) check();
            knot(i * m.substeps + j);
        }
    }
}
}
