#pragma once

#include <cstddef>
#include <memory>
#include <string>

namespace pyrrha
{
class Digest
{
public:
    Digest();
    ~Digest();
    void update(const void* bytes, std::size_t length);
    std::string finish();

private:
    struct Context;
    std::unique_ptr<Context> context;
};
}
