#pragma once

#include <pyrrha/digest.h>
#include <pyrrha/job.h>

#include <windows.h>

#include <array>
#include <stdexcept>

namespace pyrrha::review
{
inline void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

// Suppress modification, replacement and deletion while verification and the
// rolling analysis use independently opened read handles. Permit other readers.
class ReadGuard
{
    HANDLE handle;

  public:
    explicit ReadGuard(const fs::path& path, bool directory = false)
        : handle(CreateFileW(
              path.c_str(), directory ? FILE_READ_ATTRIBUTES : GENERIC_READ,
              directory ? FILE_SHARE_READ | FILE_SHARE_WRITE : FILE_SHARE_READ, nullptr, OPEN_EXISTING,
              FILE_FLAG_OPEN_REPARSE_POINT | (directory ? FILE_FLAG_BACKUP_SEMANTICS : 0), nullptr))
    {
        if (handle == INVALID_HANDLE_VALUE)
            throw std::runtime_error("Review input is missing or being edited");
        BY_HANDLE_FILE_INFORMATION info{};
        if (!GetFileInformationByHandle(handle, &info) ||
            (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) ||
            bool(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != directory)
        {
            CloseHandle(handle);
            throw std::runtime_error("Unexpected redirected review input");
        }
    }
    ~ReadGuard() { CloseHandle(handle); }
    ReadGuard(const ReadGuard&) = delete;
    ReadGuard& operator=(const ReadGuard&) = delete;

    std::string manifestHash(const Checkpoint& cancel)
    {
        Digest digest;
        std::array<char, 65536> block;
        std::uint64_t total = 0;
        for (;;)
        {
            cancel();
            DWORD n = 0;
            if (!ReadFile(handle, block.data(), static_cast<DWORD>(block.size()), &n, nullptr))
                throw std::runtime_error("Failed to read the review manifest");
            if (!n) break;
            total += n;
            require(total <= (128ull << 20), "Oversize review manifest");
            digest.update(block.data(), n);
        }
        return digest.finish();
    }
};
}
