#include "digest.h"

#include <windows.h>
#include <bcrypt.h>

#include <algorithm>
#include <stdexcept>

namespace pyrrha
{
namespace
{
void checkHash(NTSTATUS status)
{
    if(status < 0) throw std::runtime_error("SHA-256 operation failed");
}

struct Provider
{
    BCRYPT_ALG_HANDLE handle = nullptr;
    Provider() { checkHash(BCryptOpenAlgorithmProvider(&handle, BCRYPT_SHA256_ALGORITHM, nullptr, 0)); }
    ~Provider() { BCryptCloseAlgorithmProvider(handle, 0); }
};
}

struct Digest::Context
{
    BCRYPT_HASH_HANDLE handle = nullptr;
    Context()
    {
        static const Provider provider;
        checkHash(BCryptCreateHash(provider.handle, &handle, nullptr, 0, nullptr, 0, 0));
    }
    ~Context() { BCryptDestroyHash(handle); }
};

Digest::Digest() : context(std::make_unique<Context>()) {}
Digest::~Digest() = default;

void Digest::update(const void* bytes, std::size_t length)
{
    auto* cursor = static_cast<const unsigned char*>(bytes);
    while(length != 0)
    {
        auto count = static_cast<ULONG>(std::min<std::size_t>(length, 1u << 30));
        checkHash(BCryptHashData(context->handle, const_cast<PUCHAR>(cursor), count, 0));
        cursor += count;
        length -= count;
    }
}

std::string Digest::finish()
{
    unsigned char hash[32];
    checkHash(BCryptFinishHash(context->handle, hash, sizeof hash, 0));
    constexpr auto hex = "0123456789abcdef";
    std::string result;
    result.reserve(64);
    for(auto byte : hash)
    {
        result += hex[byte >> 4];
        result += hex[byte & 15];
    }
    return result;
}
}
