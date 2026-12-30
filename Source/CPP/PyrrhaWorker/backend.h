#pragma once

#include <pyrrha/job.h>

// Both workers use the same command, progress, cancellation and publication
// logic. The linker selects one backend per executable.
namespace pyrrha::backend
{
const char* workerName();
const char* version();
std::string check();
using Append = std::function<void(const Positions&, const std::vector<ContactFrame>&)>;
using Intermediate = std::function<void(int, const Positions&, const std::vector<ContactFrame>&)>;
#ifdef PYRRHA_UIPC_VERSION
struct SolveTiming;
SolveTiming compute(const Job& job, const Append& append, const Checkpoint& cancel, const Intermediate& between);
#else
void compute(const Job& job, const Append& append, const Checkpoint& cancel);
#endif
}
