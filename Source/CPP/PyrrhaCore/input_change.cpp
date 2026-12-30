#include "input_change.h"
#include <cmath>
#include <cstring>
#include <stdexcept>

namespace pyrrha
{
namespace
{
using Json = nlohmann::json;

template <class T>
std::size_t mismatch(const std::vector<T>& a, const std::vector<T>& b)
{
    if(a.size() != b.size()) throw std::runtime_error("Changed reference size");
    if(a.empty() || std::memcmp(a.data(), b.data(), a.size() * sizeof(T)) == 0) return a.size();
    for(std::size_t i = 0; i < a.size(); ++i)
        if(std::memcmp(&a[i], &b[i], sizeof(T)) != 0) return i;
    return a.size();
}

void direct(const fs::path& path)
{
    if(fs::canonical(path) != path) throw std::runtime_error("Redirected capture reference");
}
}

void InputComparison::remember(const fs::path& path)
{
    direct(path);
    if(!fs::is_regular_file(path)) throw std::runtime_error("Expected a regular reference file");
    files.emplace(path, std::make_pair(fs::last_write_time(path), fs::file_size(path)));
}

bool InputComparison::unchanged() const
{
    try
    {
        for(const auto& [path, stamp] : files)
        {
            direct(path);
            if(fs::last_write_time(path) != stamp.first || fs::file_size(path) != stamp.second) return false;
        }
        return true;
    }
    catch(const std::exception&) { return false; }
}

InputComparison::InputComparison(const Job& current, const fs::path& manifest)
{
    try
    {
        auto folder = manifest.parent_path();
        const auto base = fs::canonical(folder.parent_path()) / folder.filename();
        direct(base);
        remember(base / "job.json");
        direct(base / "input");
        for(const auto& file : fs::directory_iterator(base / "input"))
        {
            if(files.size() > 32) throw std::runtime_error("Unexpected reference files");
            remember(file.path());
        }
        old = loadJob(base / "job.json");
        if(old.spec.jobId != folder.filename().u8string() || old.spec.clothId != current.spec.clothId)
            throw std::runtime_error("Different garment or job");
        settings(current);
        if(change.is_null() && old.spec.hasDrives())
            stream = std::make_unique<DriveReader>(old);
    }
    catch(const std::exception&)
    {
        // Cached output may outlive the input streams. Still compute the full
        // current fingerprint in exactly the same way as an ordinary compare.
        found("unavailable");
    }
}

void InputComparison::found(const char* field, std::uint64_t step, const std::string& id)
{
    change = {{"field", field}, {"step", step}};
    if(!id.empty()) change["id"] = id;
}

void InputComparison::settings(const Job& current)
{
    const auto& a = old.spec;
    const auto& b = current.spec;
    if(a.start != b.start || a.end != b.end || a.fps != b.fps) return found("timeline");
    if(a.backend != b.backend || a.physics.has_value() != b.physics.has_value()) return found("backend");
    if(old.topologyHash != current.topologyHash || a.vertices != b.vertices) return found("topology");
    if(!a.physics) return;
    const auto left = capturedPhysics(*a.physics), right = capturedPhysics(*b.physics);
    for(const auto* key : {"substeps", "initialization", "restFrame", "fixedWorldVertices", "material",
                           "selfContact", "gravityY", "solver", "stitches", "colliders", "drives"})
    {
        const auto x = left.find(key), y = right.find(key);
        if(x == left.end() && y == right.end()) continue;
        if(x != left.end() && y != right.end() && *x == *y) continue;
        if(std::strcmp(key,"drives") == 0 || std::strcmp(key,"colliders") == 0 || std::strcmp(key,"stitches") == 0)
        {
            // The capture contract sorts each list by persistent identity.
            auto entries = [](const Json& list, const char* field) {
                Json byId = Json::object();
                if(list.contains(field))
                    for(const auto& item : list.at(field))
                        byId[item.at("id").get<std::string>()] = item;
                return byId;
            };
            const auto previous = entries(left,key), next = entries(right,key);
            for(const auto& [id, value] : previous.items())
                if(!next.contains(id) || next.at(id) != value) return found(key,0,id);
            for(const auto& [id, value] : next.items())
                if(!previous.contains(id)) return found(key,0,id);
        }
        return found(key);
    }
    if(left != right || old.colliderTriangles != current.colliderTriangles) return found("configuration");
    const auto& m = old.driveMap;
    auto index = mismatch(m.vertices, current.driveMap.vertices);
    if(index < m.vertices.size()) return channel("binding", index, 0);
    index = mismatch(m.weights, current.driveMap.weights);
    if(index < m.weights.size()) return channel("weights", index, 0);
}

void InputComparison::channel(const char* field, std::size_t point, std::uint64_t step, bool normal)
{
    std::size_t base = 0;
    for(const auto& d : old.spec.physics->drives)
    {
        if(!normal || d.usesNormal())
        {
            if(point < d.points)
            {
                found(field,step,d.id);
                change["vertex"] = old.driveMap.vertices.at(base + point);
                return;
            }
            point -= d.points;
        }
        base += d.points;
    }
    throw std::runtime_error("Unknown reference channel");
}

void InputComparison::input(const Positions& points, std::uint64_t frame)
{
    if(!change.is_null()) return;
    try
    {
        auto i = mismatch(points, inputFrame(old, old.spec.start + static_cast<int>(frame)));
        if(i < points.size())
        {
            found(frame ? "source" : "rest", frame * (old.spec.physics ? old.spec.physics->substeps : 1));
            change["vertex"] = i / 3;
        }
    }
    catch(const std::exception&) { found("unavailable"); }
}

void InputComparison::motion(const Positions& points)
{
    if(!change.is_null()) return;
    try
    {
        const auto index = motionStep++;
        auto i = mismatch(points, motionSample(old, index));
        if(i == points.size()) return;
        i /= 3;
        for(const auto& body : old.spec.physics->colliders)
        {
            if(i < body.vertices)
            {
                found("motion",index,body.id);
                change["vertex"] = i;
                return;
            }
            i -= body.vertices;
        }
        found("unavailable");
    }
    catch(const std::exception&) { found("unavailable"); }
}

void InputComparison::drive(const DriveSample& sample)
{
    if(!change.is_null()) return;
    try
    {
        const auto step = driveStep++;
        stream->read(step, original);
        auto i = mismatch(sample.strengths, original.strengths);
        if(i < sample.strengths.size())
        {
            found("strength",step,old.spec.physics->drives[i].id);
            change["before"] = original.strengths[i];
            change["after"] = sample.strengths[i];
            return;
        }
        i = mismatch(sample.targets, original.targets);
        if(i < sample.targets.size()) return channel("target", i/3, step);
        i = mismatch(sample.normals, original.normals);
        if(i < sample.normals.size()) channel("normal", i/3, step, true);
    }
    catch(const std::exception&) { found("unavailable"); }
}

std::string InputComparison::result(const std::string& hash) const
{
    auto info = change;
    if(hash == old.inputHash && (change.is_null() || change.at("field") != "unavailable"))
        info = {{"field", "same"}};
    else if(info.is_null() || !unchanged()) info = {{"field", "unavailable"}};
    return Json{{"schemaVersion", 1}, {"inputHash", hash}, {"referenceHash", old.inputHash},
                {"change", info}}.dump();
}
}
