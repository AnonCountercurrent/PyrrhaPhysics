#include "mesh_io.h"
#include <pyrrha/material_raster.h>

#include <chrono>
#include <iomanip>
#include <iostream>

using namespace pyrrha;
using Clock = std::chrono::steady_clock;

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if(argc!=5) throw std::invalid_argument("Expected two fixtures, size and new output");
        fs::path output(argv[4]);
        if(fs::exists(output)) throw std::runtime_error("Output already exists");
        std::ifstream input(fs::path(argv[1]),std::ios::binary), layout(fs::path(argv[2]),std::ios::binary);
        auto n = fixture::read<int>(input);
        fixture::Mesh a(input), b(input);
        auto count = fixture::read<std::uint32_t>(layout);
        auto uv = fixture::readVector<float>(layout,2ull*count);
        auto ids = fixture::readVector<std::uint32_t>(layout,b.faces.size());
        if(input.peek()!=EOF || layout.peek()!=EOF) throw std::invalid_argument("Extra fixture data");
        MaterialMap map(a.view(),b.view(),{n});
        auto size = static_cast<std::uint32_t>(std::stoul(argv[3]));
        auto start = Clock::now();
        MaterialRaster grid(std::move(map),{b.faces,uv,ids},size,size);
        double ms = std::chrono::duration<double,std::milli>(Clock::now()-start).count();
        const auto& s = grid.stats();
        std::ofstream file(output,std::ios::binary);
        file.exceptions(std::ios::failbit | std::ios::badbit);
        static_assert(sizeof(Texel)==12);
        fixture::write(file,grid.pixels());
        file.close();
        std::cout << std::setprecision(16) << ms << ' ' << s.area << ' ' << s.islands << ' '
                  << s.seams << ' ' << s.boundary << ' ' << s.mirrored << ' ' << s.covered << ' '
                  << s.missedSource << ' ' << s.missedReceiver << ' ' << s.missedIslands << '\n';
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
