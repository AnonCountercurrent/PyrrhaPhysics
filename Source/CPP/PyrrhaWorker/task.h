#pragma once

#include "backend.h"
#include <windows.h>
#include <chrono>
#include <iostream>
#include <stdexcept>

namespace pyrrha::worker
{
class Log
{
    HANDLE file;

  public:
    explicit Log(const fs::path& directory)
        : file(CreateFileW((directory / "worker.log").c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr,
                           CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr))
    {
        if (file == INVALID_HANDLE_VALUE)
            throw std::runtime_error("Job already attempted or log not writable. Capture a new job.");
    }
    ~Log() { CloseHandle(file); }
    Log(const Log&) = delete;
    Log& operator=(const Log&) = delete;

    void line(const std::string& message)
    {
        auto text = message + "\r\n";
        DWORD written;
        if (!WriteFile(file, text.data(), static_cast<DWORD>(text.size()), &written, nullptr))
            std::cerr << text;
    }
};

struct Cancelled
{
};

struct Task
{
    using Clock = std::chrono::steady_clock;
    const fs::path directory;
    Log log;
    std::uint64_t completed = 0, total = 0;
    Clock::time_point next = Clock::now();

    explicit Task(const fs::path& path) : directory(path), log(directory) {}

    void check() const
    {
        if (fs::exists(directory / "cancel.request")) throw Cancelled{};
    }

    void report(const std::string& phase, const std::string& message = {})
    {
        log.line(phase + " " + std::to_string(completed) + "/" + std::to_string(total) + " " + message);
        writeStatus(directory, phase, completed, total, message);
        next = Clock::now() + std::chrono::milliseconds(100);
    }

    void frame()
    {
        ++completed;
        if (Clock::now() >= next)
        {
            writeStatus(directory, "processing", completed, total);
            next = Clock::now() + std::chrono::milliseconds(100);
        }
    }
};

#ifdef PYRRHA_UIPC_VERSION
void checkLayerDirectory(const fs::path& file);
void computeLayers(Task& task);
#endif
}
