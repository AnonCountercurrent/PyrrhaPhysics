#pragma once

#include <algorithm>
#include <exception>
#include <execution>
#include <mutex>
#include <vector>

namespace pyrrha::physics
{
// A standard parallel algorithm terminates the process if its callback
// throws. Finish the independent tasks and report failure on the caller.
template<class T, class F>
void forIndependent(const std::vector<T>& tasks, const F& run)
{
    if(tasks.size() < 2)
    {
        for(const auto& task : tasks) run(task);
        return;
    }
    std::exception_ptr error;
    std::once_flag first;
    std::for_each(std::execution::par, tasks.begin(), tasks.end(), [&](const T& task) {
        try { run(task); }
        catch(...) { std::call_once(first, [&] { error = std::current_exception(); }); }
    });
    if(error) std::rethrow_exception(error);
}
}
