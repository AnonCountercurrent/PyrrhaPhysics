#pragma once

#include <pyrrha/job.h>
#include <initializer_list>
#include <memory>

namespace pyrrha::bake
{
// A single publisher owns a new directory and the listed output names.
// Never adopt or recursively clear a previous task's staging directory.
class Package
{
  public:
    Package(const fs::path& output, std::initializer_list<const char*> names);
    Package(const Package&) = delete;
    Package& operator=(const Package&) = delete;
    ~Package();
    const fs::path& staging() const { return pending; }
    void track(const fs::path& name);
    void publish();

  private:
    struct Lock;
    std::unique_ptr<Lock> lock;
    fs::path target, pending;
    std::vector<fs::path> files;
    bool ready = false;
};

void checkPackagePath(const fs::path& directory);
std::vector<std::uint8_t> readPacket(const fs::path& file, std::size_t size, const Checkpoint& check);
void writePacket(const fs::path& file, const std::vector<std::uint8_t>& data, const Checkpoint& check);
}
