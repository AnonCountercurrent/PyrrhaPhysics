#pragma once

#include <pyrrha/job.h>
#include <windows.h>
#include <limits>
#include <stdexcept>

namespace pyrrha::fitFiles
{
// Exclusive creation. Only the owner of a private staging directory may discard its files.
class NewFile
{
    static void check(bool ok, const char* message)
    {
        if (!ok) throw std::runtime_error(message);
    }
    fs::path path;
    HANDLE stream = INVALID_HANDLE_VALUE;
    bool owned = false;

  public:
    NewFile() = default;
    NewFile(const NewFile&) = delete;
    NewFile& operator=(const NewFile&) = delete;
    ~NewFile()
    {
        if (stream != INVALID_HANDLE_VALUE) CloseHandle(stream);
    }

    void open(const fs::path& file)
    {
        path = file;
        stream = CreateFileW(path.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr, CREATE_NEW,
                             FILE_ATTRIBUTE_NORMAL, nullptr);
        check(stream != INVALID_HANDLE_VALUE, "Cannot create a private clip file");
        owned = true;
    }

    void append(const void* data, std::size_t bytes)
    {
        DWORD written = 0;
        check(bytes <= std::numeric_limits<DWORD>::max() &&
                  WriteFile(stream, data, static_cast<DWORD>(bytes), &written, nullptr) && written == bytes,
              "Cannot write complete clip data");
    }

    void finish()
    {
        if (stream == INVALID_HANDLE_VALUE) return;
        const bool ok = CloseHandle(stream);
        stream = INVALID_HANDLE_VALUE;
        check(ok, "Cannot close clip stream");
    }

    void discard() noexcept
    {
        if (stream != INVALID_HANDLE_VALUE) CloseHandle(stream);
        stream = INVALID_HANDLE_VALUE;
        if (owned && DeleteFileW(path.c_str())) owned = false;
    }

    void save(const fs::path& file, const std::string& bytes)
    {
        open(file);
        append(bytes.data(), bytes.size());
        finish();
    }
};
}
