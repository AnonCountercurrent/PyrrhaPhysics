#pragma once

// Binary fixtures from the independent Python reference scripts.
#include <pyrrha/clearance.h>
#include <fstream>
#include <stdexcept>
#include <type_traits>

namespace fixture
{
using namespace pyrrha;

template<class T> T read(std::istream& file)
{
    static_assert(std::is_arithmetic_v<T>);
    T x;
    file.read(reinterpret_cast<char*>(&x),sizeof x);
    if(!file) throw std::runtime_error("Truncated fixture");
    return x;
}

template<class T> std::vector<T> readVector(std::istream& file, std::size_t n)
{
    static_assert(std::is_arithmetic_v<T>);
    if(n>270000000) throw std::runtime_error("Fixture too large");
    std::vector<T> v(n);
    file.read(reinterpret_cast<char*>(v.data()),sizeof(T)*n);
    if(!file) throw std::runtime_error("Truncated vector");
    return v;
}

template<class T> void write(std::ostream& file, const std::vector<T>& values)
{
    static_assert(std::is_trivially_copyable_v<T>);
    file.write(reinterpret_cast<const char*>(values.data()),values.size()*sizeof(T));
    if(!file) throw std::runtime_error("Fixture write failed");
}

struct Mesh
{
    Positions points;
    Indices faces;
    explicit Mesh(std::istream& file)
    {
        auto n = read<std::uint32_t>(file), m = read<std::uint32_t>(file);
        if(n>10000000 || m>30000000) throw std::runtime_error("Fixture too large");
        points = readVector<float>(file,n*3);
        faces = readVector<std::uint32_t>(file,m*3);
    }
    SurfaceView view() const { return {points,faces}; }
};
}
