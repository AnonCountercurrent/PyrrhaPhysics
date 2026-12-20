#include <pyrrha/material_map.h>
#include "mesh_io.h"
#include <chrono>
#include <iomanip>
#include <iostream>

using namespace pyrrha;

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if(argc!=3) throw std::invalid_argument("Expected fixture and new output");
        fs::path output(argv[2]);
        if(fs::exists(output)) throw std::runtime_error("Output already exists");
        std::ifstream input(fs::path(argv[1]),std::ios::binary);
        auto n = fixture::read<std::int32_t>(input);
        fixture::Mesh a(input), b(input);
        if(input.peek()!=EOF) throw std::invalid_argument("Extra fixture data");
        auto start = std::chrono::steady_clock::now();
        MaterialMap map(a.view(),b.view(),{n});
        double ms = std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
        std::ofstream file(output,std::ios::binary);
        file.exceptions(std::ios::failbit | std::ios::badbit);
        static_assert(sizeof(MaterialCell)==7*4);
        fixture::write(file,map.anchors());
        fixture::write(file,map.cells());
        file.close();
        std::cout << std::setprecision(14) << ms << ' ' << map.maxError() << ' '
                  << map.sourceHash() << ' ' << map.receiverHash() << '\n';
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
