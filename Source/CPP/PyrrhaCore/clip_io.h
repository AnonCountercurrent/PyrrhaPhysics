#pragma once

#include <pyrrha/fit_clip.h>

namespace pyrrha::fitFiles
{
class ClipWriter
{
  public:
    ClipWriter(const fs::path& project, const std::string& id);
    ~ClipWriter();
    void append(const Positions& original, const Positions& fitted);
    void interior(const Positions& points);
    std::string publish(const std::string& metadata, const Checkpoint& check);

  private:
    struct State;
    std::unique_ptr<State> state;
};
}
