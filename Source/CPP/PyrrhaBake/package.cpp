#include "package.h"

#include <windows.h>
#include <objbase.h>

#include <algorithm>
#include <fstream>
#include <stdexcept>
#include <system_error>

namespace pyrrha::bake
{
namespace
{
bool plain(const fs::path& dir)
{
    auto flags = GetFileAttributesW(dir.c_str());
    return flags != INVALID_FILE_ATTRIBUTES && (flags & FILE_ATTRIBUTE_DIRECTORY) &&
           !(flags & FILE_ATTRIBUTE_REPARSE_POINT);
}
constexpr std::size_t block = 1024 * 1024;
}

void checkPackagePath(const fs::path& directory)
{
    if (!plain(directory)) throw std::runtime_error("Missing or redirected package directory");
}

struct Package::Lock
{
    HANDLE file;
    explicit Lock(const fs::path& path)
    {
        file = CreateFileW(path.c_str(), GENERIC_WRITE | DELETE, 0, nullptr, CREATE_NEW,
                           FILE_FLAG_DELETE_ON_CLOSE, nullptr);
        if (file == INVALID_HANDLE_VALUE)
            throw std::runtime_error("A publisher is active or the directory is not writable");
    }
    ~Lock() { CloseHandle(file); }
};

Package::Package(const fs::path& output, std::initializer_list<const char*> names)
    : target(output), files(names.begin(), names.end())
{
    const auto parent = output.parent_path();
    checkPackagePath(parent);
    const auto prefix = L"." + output.filename().wstring();
    lock = std::make_unique<Lock>(parent / (prefix + L".lock"));
    if (fs::exists(output))
        throw std::runtime_error("Already published. Verify this version or create a new request.");
    GUID guid;
    wchar_t token[39]{};
    if (FAILED(CoCreateGuid(&guid)) || StringFromGUID2(guid, token, 39) != 39)
        throw std::runtime_error("Cannot name staging directory");
    pending = parent / (prefix + L"-" + token + L".partial");
    if (!fs::create_directory(pending)) throw std::runtime_error("Cannot create staging directory");
}

Package::~Package()
{
    if (ready || !plain(pending)) return;
    for (const auto& name : files)
        DeleteFileW((pending / name).c_str());
    RemoveDirectoryW(pending.c_str());
}

void Package::track(const fs::path& name)
{
    if (name.empty() || name.filename() != name || name == "." || name == "..")
        throw std::invalid_argument("Expected a package file name");
    files.push_back(name);
}

void Package::publish()
{
    checkPackagePath(pending);
    if (!MoveFileExW(pending.c_str(), target.c_str(), MOVEFILE_WRITE_THROUGH))
        throw std::system_error(GetLastError(), std::system_category(), "Publish atlas result");
    ready = true;
}

std::vector<std::uint8_t> readPacket(const fs::path& file, std::size_t size, const Checkpoint& check)
{
    const auto flags = GetFileAttributesW(file.c_str());
    if (flags == INVALID_FILE_ATTRIBUTES ||
        (flags & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)) || !size ||
        size > 1024ull * 1024 * 1024 || fs::file_size(file) != size)
        throw std::runtime_error("Invalid package file or size");
    std::ifstream input(file, std::ios::binary);
    std::vector<std::uint8_t> bytes(size);
    for (std::size_t i = 0; i < size; i += block)
    {
        check();
        if (!input.read(reinterpret_cast<char*>(&bytes[i]), std::min(block, size - i)))
            throw std::runtime_error("Truncated package file");
    }
    if (input.peek() != EOF) throw std::runtime_error("Changed package length");
    return bytes;
}

void writePacket(const fs::path& file, const std::vector<std::uint8_t>& data, const Checkpoint& check)
{
    if (fs::exists(file) || fs::space(file.parent_path()).available < data.size())
        throw std::runtime_error("Insufficient space or existing output file");
    std::ofstream out(file, std::ios::binary);
    out.exceptions(std::ios::failbit | std::ios::badbit);
    for (std::size_t i = 0; i < data.size(); i += block)
    {
        check();
        out.write(reinterpret_cast<const char*>(&data[i]), std::min(block, data.size() - i));
    }
    out.close();
}
}
