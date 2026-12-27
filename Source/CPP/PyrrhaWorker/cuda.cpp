#include "solve.h"

#include <windows.h>
#include <cuda_runtime_api.h>

#include <stdexcept>

namespace pyrrha::backend
{
namespace
{
fs::path modules()
{
    wchar_t path[32768];
    auto library = GetModuleHandleW(L"uipc_core.dll");
    if(!library) throw std::runtime_error("Missing uipc_core.dll");
    auto length = GetModuleFileNameW(library, path, 32768);
    if(length == 0 || length == 32768) throw std::runtime_error("Cannot locate libuipc");
    return fs::path(path).parent_path();
}

void cudaCheck(cudaError_t error)
{
    if(error != cudaSuccess)
        throw std::runtime_error(std::string("CUDA: ") + cudaGetErrorString(error));
}
}

const char* workerName() { return "PyrrhaCudaWorker"; }
const char* version() { return "libuipc " PYRRHA_UIPC_VERSION; }

std::string check()
{
    int devices = 0;
    cudaCheck(cudaGetDeviceCount(&devices));
    if(!devices) throw std::runtime_error("No visible CUDA device.");
    cudaDeviceProp device{};
    cudaCheck(cudaGetDeviceProperties(&device, 0));
    const auto path = modules() / L"uipc_backend_cuda.dll";
    auto plugin = LoadLibraryExW(path.c_str(), nullptr, LOAD_WITH_ALTERED_SEARCH_PATH);
    if(!plugin)
        throw std::runtime_error("Cannot load CUDA module or a dependency. Windows error "
                                 + std::to_string(GetLastError()));
    // Keep the module loaded. libuipc owns its internal registration tables.
    return std::string("uipc.cuda ") + version() + " " + device.name;
}

void compute(const Job& job, const Append& append, const Checkpoint& cancel)
{
    compute(job, append, cancel, {});
}

void compute(const Job& job, const Append& append, const Checkpoint& cancel, const Intermediate& between)
{
    auto environment = settings(job);
    if(environment.sagFree)
        environment.fitProgress = [&](physics::FitStage stage, int current, int total) {
            using physics::FitStage;
            if(stage == FitStage::complete)
                writeStatus(job.directory, "processing", 1, job.spec.frames());
            else
                writeStatus(job.directory, stage == FitStage::support ? "support" :
                            stage == FitStage::factorize ? "factorize" : "equilibrium", current, total);
        };
    solve(job, modules(), job.directory, environment, append, cancel, between);
}
}
