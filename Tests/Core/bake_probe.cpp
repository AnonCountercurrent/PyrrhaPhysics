#include <pyrrha/bake.h>
#include "pose_fixture.h"

#include <chrono>
#include <iomanip>
#include <iostream>

using namespace pyrrha;
using Clock = std::chrono::steady_clock;
using fixture::Pose;

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if(argc<7) throw std::invalid_argument("Expected bind mesh, UVs, size, poses, new output, frames");
        std::ifstream data(fs::path(argv[1]),std::ios::binary), layout(fs::path(argv[2]),std::ios::binary);
        auto n = fixture::read<int>(data);
        fixture::Mesh a(data), b(data);
        auto count = fixture::read<std::uint32_t>(layout);
        auto uv = fixture::readVector<float>(layout,2ull*count);
        auto ids = fixture::readVector<std::uint32_t>(layout,b.faces.size());
        auto size = static_cast<std::uint32_t>(std::stoul(argv[3]));
        fs::path source(argv[4]), root(argv[5]);
        if(!fs::create_directory(root)) throw std::runtime_error("Output already exists");
        MaterialRaster grid(MaterialMap(a.view(),b.view(),{n}),{b.faces,uv,ids},size,size);
        std::ofstream csv(root/"stats.csv");
        csv.exceptions(std::ios::failbit|std::ios::badbit);
        csv << "frame,receiver,ms,pixels,back,far,opposed,leftHanded,minDet,meanMm,maxMm,meanDeg,maxDeg,errorDeg\n"
            << std::setprecision(15);
        for(int i=6; i<argc; ++i)
        {
            const auto label = std::to_string(std::stoi(argv[i]));
            Pose high(source/label,"high",a);
            for(std::string key : {"skin","low"})
            {
                Pose low(source/label,key,b);
                std::ofstream output(root/(label+"-"+key+".bin"),std::ios::binary);
                output.exceptions(std::ios::failbit|std::ios::badbit);
                BakeOptions options;
                auto start = Clock::now();
                auto s = bakePose(grid,{high.xyz,a.faces,high.normals},
                    {{low.xyz,b.faces,low.normals},low.tangent,low.across},options,
                    [&](std::uint32_t row,const auto& block) {
                        static_assert(sizeof(BakedTexel)==20);
                        fixture::write(output,block);
                    });
                output.close();
                double ms = std::chrono::duration<double,std::milli>(Clock::now()-start).count();
                csv << label << ',' << key << ',' << ms << ',' << s.covered << ',' << s.back << ','
                    << s.beyond << ',' << s.opposed << ',' << s.leftHanded << ',' << s.minAbsDet << ','
                    << s.meanDistanceMm << ',' << s.maxDistanceMm << ',' << s.meanAngle << ','
                    << s.maxAngle << ',' << s.maxRoundTrip << std::endl;
            }
        }
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
