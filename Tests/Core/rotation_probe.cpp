#include <pyrrha/normal_rotation.h>

#include <chrono>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <io.h>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace pyrrha;
namespace
{
template <class T> T pop(const unsigned char*& p)
{
    T value;
    std::memcpy(&value, p, sizeof(value));
    p += sizeof(value);
    return value;
}
template <class T> void put(unsigned char*& p, const T& value)
{
    std::memcpy(p, &value, sizeof(value));
    p += sizeof(value);
}
void vector(unsigned char*& p, NormalVector v)
{
    for (double component : v)
        put(p, static_cast<float>(component));
}
}

int main()
try
{
    static_assert(sizeof(NormalRgb16) == 6 && sizeof(RotationCode) == 4);
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
    std::uint32_t header[3] = {};
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof(header))) return 2;
    const unsigned count = header[0], layers = header[1];
    if (!count || count > 65536 || !layers || layers > 32 || header[2] > 1) return 2;
    std::vector<unsigned char> input(count * (12 + 10 * layers)), output(count * (25 + 17 * layers));
    if (!std::cin.read(reinterpret_cast<char*>(input.data()), input.size())) return 2;
    if (std::cin.peek() != std::char_traits<char>::eof()) return 2;
    auto start = std::chrono::steady_clock::now();
    const auto* q = input.data();
    auto* dst = output.data();
    for (unsigned k = 0; k < count; ++k)
    {
        const NormalFrame frame(pop<NormalRgb16>(q), header[2] != 0);
        const auto detail = decodeNormal(pop<NormalRgb16>(q), header[2] != 0);
        NormalMix blend;
        for (unsigned i = 0; i < layers; ++i)
        {
            const auto delta = frame.encode(pop<NormalRgb16>(q));
            blend.add(delta.code, pop<float>(q));
            NormalMix endpoint;
            endpoint.add(delta.code, 1);
            const unsigned char flags =
                delta.antipodal + 2 * delta.nearAntipode() + 4 * delta.back + 8 * delta.sideChanged;
            put(dst, delta.code);
            put(dst, flags);
            vector(dst, frame.direction(endpoint));
        }
        put(dst, static_cast<unsigned char>(blend.exceedsHalfTurn()));
        vector(dst, frame.direction(blend));
        vector(dst, frame.turn(blend, detail));
    }
    if (dst != output.data() + output.size() || q != input.data() + input.size()) return 3;
    double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
    std::cerr << seconds << '\n';
    return std::cout.write(reinterpret_cast<const char*>(output.data()), output.size()) ? 0 : 3;
}
catch (const std::exception& error)
{
    std::cerr << error.what() << '\n';
    return 1;
}
