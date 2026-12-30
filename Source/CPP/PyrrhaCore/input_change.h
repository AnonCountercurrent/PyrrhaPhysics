#pragma once

#include <pyrrha/drives.h>
#include <map>
#include <nlohmann/json.hpp>

namespace pyrrha
{
// Only used during an explicit hash-only comparison. The reference is a
// verified capture. No temporary job, editable scene data or cache positions.
class InputComparison
{
public:
    InputComparison(const Job& current, const fs::path& manifest);
    void input(const Positions& points, std::uint64_t frame);
    void motion(const Positions& points);
    void drive(const DriveSample& sample);
    std::string result(const std::string& hash) const;

private:
    Job old;
    std::map<fs::path, std::pair<fs::file_time_type, std::uintmax_t>> files;
    void remember(const fs::path& path);
    bool unchanged() const;
    std::unique_ptr<DriveReader> stream;
    DriveSample original;
    std::uint64_t motionStep = 0, driveStep = 0;
    nlohmann::json change;
    void found(const char* field, std::uint64_t step = 0, const std::string& id = {});
    void settings(const Job& current);
    void channel(const char* field, std::size_t point, std::uint64_t step, bool normal = false);
};

// Same canonical fields and effective settings as the input fingerprint.
nlohmann::json capturedPhysics(const Physics& physics);
}
