#include "files.h"
#include "pose_fixture.h"

#include <cmath>
#include <iostream>

using namespace pyrrha;
using namespace pyrrha::bake;

namespace
{
void test(const fs::path& dir, unsigned bits, const std::string& mode)
{
    PoseFormat format{7,3,-9,bits};
    if(mode=="depth") format.bits=12;
    if(mode=="empty") format.width=0;
    int count=0;
    publishPose(dir,format,[&](const BakeRows& sink) {
        BakeStats stats;
        for(unsigned r=0; r<3; ++r)
        {
            if(mode=="short" && r==2) break;
            std::vector<BakedTexel> row(7);
            for(unsigned c=0; c<6; ++c)
            {
                auto& p=row[c];
                p.direction={0,0,0};
                p.direction[(c+r)%3]=(c<3 ? 1.f : -1.f);
                p.distanceMm=static_cast<float>(7*r+c);
                p.flags=sampleValid;
                ++stats.covered;
                if(p.direction[2]<=0) { p.flags|=sampleBack; ++stats.back; }
                if(p.distanceMm>5) { p.flags|=sampleFar; ++stats.beyond; }
            }
            if(mode=="bad" && r==1) row[0].direction[0]=std::numeric_limits<float>::infinity();
            sink(mode=="order" ? 2 : r,row);
        }
        return stats;
    },[&] {
        if(++count==6 && mode=="cancel") throw std::runtime_error("cancel");
    });
}
}

int wmain(int argc,wchar_t** argv)
{
    try
    {
        if(argc==4)
        {
            test(argv[1],static_cast<unsigned>(std::stoul(argv[2])),fs::path(argv[3]).u8string());
            return 0;
        }
        if(argc!=10 && argc!=11) throw std::invalid_argument("Expected map, UVs, size, poses, output, frame, target, bits, flip");
        std::ifstream data(fs::path(argv[1]),std::ios::binary), layout(fs::path(argv[2]),std::ios::binary);
        auto n=fixture::read<int>(data);
        fixture::Mesh a(data), b(data);
        auto count=fixture::read<std::uint32_t>(layout);
        auto uv=fixture::readVector<float>(layout,2ull*count);
        auto ids=fixture::readVector<std::uint32_t>(layout,b.faces.size());
        auto size=static_cast<unsigned>(std::stoul(argv[3]));
        MaterialRaster grid(MaterialMap(a.view(),b.view(),{n}),{b.faces,uv,ids},size,size);
        if(argc==11) grid.setPadding(static_cast<unsigned>(std::stoul(argv[10])));
        fs::path source(argv[4]),output(argv[5]);
        PoseFormat format{size,size,std::stoi(argv[6]),static_cast<unsigned>(std::stoul(argv[8])),std::stoi(argv[9])==1};
        auto folder=source/std::to_string(format.frame);
        const auto name=fs::path(argv[7]).u8string();
        if(name!="skin" && name!="low") throw std::invalid_argument("Wrong test target");
        fixture::Pose high(folder,"high",a),low(folder,name,b);
        BakeOptions options;
        options.invertGreen=format.invertGreen;
        auto hash=publishPose(output,format,[&](const BakeRows& sink) {
            return bakePose(grid,{high.xyz,a.faces,high.normals},
                            {{low.xyz,b.faces,low.normals},low.tangent,low.across},options,sink);
        });
        std::cout << hash << '\n';
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
