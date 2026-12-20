#include "clip_io.h"
#include "fit_io.h"
#include "clip_file.h"

#include <windows.h>
#include <system_error>

namespace pyrrha::fitFiles
{
namespace
{
void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}
}

struct ClipWriter::State
{
    std::string id;
    fs::path pending, destination;
    NewFile original, points, extra, manifest, checksum;
    bool motion = false;
    bool active = false, rejected = false;
    std::size_t count = 0;

    ~State()
    {
        if (!active) return;
        const auto attrs = GetFileAttributesW(pending.c_str());
        if (attrs == INVALID_FILE_ATTRIBUTES || (attrs & FILE_ATTRIBUTE_REPARSE_POINT)) return;
        original.discard();
        points.discard();
        extra.discard();
        manifest.discard();
        checksum.discard();
        RemoveDirectoryW(pending.c_str());
    }
};

ClipWriter::ClipWriter(const fs::path& project, const std::string& id) : state(std::make_unique<State>())
{
    require(hex(id, 32), "Invalid fit clip task ID");
    auto base = fs::canonical(project);
    for (auto name : {"data", "pyrrha", "fitClips"})
    {
        base /= name;
        fs::create_directory(base);
        regular(base, true);
    }
    auto& s = *state;
    s.id = id;
    s.pending = base / (".partial-" + id);
    s.destination = base / id;
    require(!fs::exists(s.destination) && fs::create_directory(s.pending), "Fit clip ID already used");
    s.active = true;
    s.original.open(s.pending / "original.bin");
    s.points.open(s.pending / "points.bin");
}

ClipWriter::~ClipWriter() = default;

void ClipWriter::append(const Positions& original, const Positions& fitted)
{
    auto& s = *state;
    require(s.active && !original.empty() && (fitted.empty() || fitted.size() == original.size()),
            "Invalid fit clip sample");
    ++s.count;
    if (s.rejected) return;
    if (fitted.empty())
    {
        s.original.discard();
        s.points.discard();
        s.extra.discard();
        s.rejected = true;
        return;
    }
    s.original.append(original.data(), original.size() * sizeof(float));
    s.points.append(fitted.data(), fitted.size() * sizeof(float));
}

void ClipWriter::interior(const Positions& data)
{
    auto& s = *state;
    require(s.active && !s.rejected && !data.empty(), "Invalid interior fit sample");
    if (!s.motion)
    {
        s.extra.open(s.pending / "substeps.bin");
        s.motion = true;
    }
    s.extra.append(data.data(), data.size() * sizeof(float));
}

std::string ClipWriter::publish(const std::string& metadata, const Checkpoint& check)
{
    auto& s = *state;
    require(s.active && metadata.size() <= (32ull << 20), "Fit clip manifest exceeds size limit");
    s.original.finish();
    s.points.finish();
    s.extra.finish();
    const auto sha = digest(metadata);
    s.manifest.save(s.pending / "clip.json", metadata);
    s.checksum.save(s.pending / "clip.sha256", sha + "\n");
    FitClip review(s.pending, s.id, sha, true);
    const auto& m = review.info();
    require(m.accepted != s.rejected && std::int64_t(m.last) - m.first + 1 == s.count,
            "Incomplete fit clip");
    if (m.accepted) review.verifySamples(check);
    if (check) check();
    if (!MoveFileW(s.pending.c_str(), s.destination.c_str()))
        throw std::system_error(GetLastError(), std::system_category(), "Fit clip publication failed");
    s.active = false;
    return sha;
}
}
