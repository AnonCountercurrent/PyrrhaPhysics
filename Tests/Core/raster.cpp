#include <pyrrha/material_raster.h>
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

namespace
{
void check(bool ok)
{
    if(!ok) throw std::runtime_error("Unexpected UV coverage");
}
template<class Operation> void rejected(Operation op, const char* token)
{
    try { op(); }
    catch(const std::exception& e)
    {
        if(std::string(e.what()).find(token) != std::string::npos) return;
        throw;
    }
    check(false);
}
}

int main()
{
    const Positions xyz{0,0,0, 1,0,0, 0,1,0, 1,1,0};
    const Indices faces{0,1,2, 2,1,3};
    const Positions fine{0,0,0, 1,0,0, 0,1,0, 1,1,0, .5f,.5f,0};
    const Indices split{0,1,4, 4,2,0, 2,4,3, 3,4,1};
    const SurfaceView mesh{xyz,faces};
    const MaterialMap map({fine,split},mesh,{2});
    const std::vector<float> tile{0,0,1,0,0,1,1,1};
    for(auto size : {1u,2u,7u,32u,103u})
    {
        for(auto width : {size,size+2})
        {
            MaterialRaster image(map,{faces,tile,faces},width,size);
            const auto& stats = image.stats();
            check(stats.covered==size*width && stats.area==1.0 && !stats.seams &&
                  !stats.mirrored && stats.boundary==4 && stats.islands==1);
            for(unsigned y=0; y<size; ++y)
                for(unsigned x=0; x<width; ++x)
                {
                    auto t = image.pixels()[width*y+x];
                    auto f = map.cells()[t.triangle].receiver;
                    auto b = image.receiverWeights(t);
                    double u=0,v=0;
                    for(int c=0; c<3; ++c)
                    {
                        u += b[c]*tile[2*faces[3*f+c]];
                        v += b[c]*tile[2*faces[3*f+c]+1];
                    }
                    check(std::abs(u-(x+.5)/width)<5.e-8 && std::abs(v-1+(y+.5)/size)<5.e-8);
                }
        }
    }
    // One mirrored UV island. Its edge is coincident, its interior disjoint.
    const Indices ids{0,1,2,3,4,5};
    std::vector<float> islands{0,0,1,0,0,1, 1,0,0,1,1,1};
    MaterialRaster seam(map,{faces,islands,ids},64,64);
    check(seam.stats().islands==2 && seam.stats().seams==1 &&
          seam.stats().mirrored==1 && seam.stats().covered==4096);
    islands[6] = .99999994f; // less than a pixel even at 8K
    rejected([&]{ MaterialRaster bad(map,{faces,islands,ids},2,3); }, "Overlapping");
    islands[6] = 1;
    islands[10] = 0;
    rejected([&]{ MaterialRaster bad(map,{faces,islands,ids},4,4); }, "Degenerate");
    islands[10] = 1.01f;
    rejected([&]{ MaterialRaster bad(map,{faces,islands,ids},4,4); }, "single UV tile");
    auto missing = ids;
    missing[5] = Texel::empty;
    rejected([&]{ MaterialRaster bad(map,{faces,islands,missing},4,4); }, "Missing UV");
    std::vector<float> tiny{0,0,.0001f,0,0,.0001f,.0001f,.0001f};
    MaterialRaster empty(map,{faces,tiny,faces},16,16);
    check(empty.stats().covered==0 && empty.stats().missedSource==4 &&
          empty.stats().missedReceiver==2 && empty.stats().missedIslands==1);
    rejected([&]{ empty.receiverWeights(empty.pixels()[0]); }, "Uncovered");
    rejected([&]{ MaterialRaster bad(map,{faces,tile,faces},8193,1); }, "dimensions");
    rejected([&]{ MaterialRaster bad(map,{faces,tile,faces},4,4,[]{throw std::runtime_error("stop");}); }, "stop");
    std::cout << "Verified pixel centers, interior ownership, mirror seams and subpixel overlap.\n";
}
