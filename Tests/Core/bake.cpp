#include <pyrrha/bake.h>

#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

namespace
{
void check(bool value)
{
    if(!value) throw std::runtime_error("Unexpected pose result");
}
template<class Operation> void rejected(Operation op, const char* token)
{
    try { op(); }
    catch(const std::exception& e)
    {
        if(std::string(e.what()).find(token)!=std::string::npos) return;
        throw;
    }
    check(false);
}
Positions axis(float x,float y,float z) { return {x,y,z, x,y,z, x,y,z}; }
}

int main()
{
    const Positions bind{0,0,0, 1,0,0, 0,1,0};
    const Indices tri{0,1,2};
    const std::vector<float> uv{0,0, 1,0, 0,1};
    SurfaceView mesh{bind,tri};
    MaterialMap map(mesh,mesh,{1});
    MaterialRaster image(map,{tri,uv,tri},2,2);
    check(image.stats().covered==1);
    std::vector<double> source{0,0,.01, 1,0,.01, 0,1,.01};
    const std::vector<double> low(bind.begin(),bind.end());
    auto high = axis(1.6f,.8f,-1), n = axis(0,0,1);
    auto t = axis(1,0,0), b = axis(.6f,.8f,0);
    BakeSurface input{source,tri,high};
    BakeReceiver target{{low,tri,n},t,b};
    std::vector<BakedTexel> output;
    BakeOptions opts;
    opts.blockRows=1;
    auto collect = [&](unsigned row,const auto& block) {
        check(row*2==output.size() && block.size()==2);
        output.insert(output.end(),block.begin(),block.end());
    };
    auto run = [&] {
        output.clear();
        return bakePose(image,input,target,opts,collect);
    };
    auto stats = run();
    check(stats.covered==1 && stats.beyond==1 && stats.opposed==1 && stats.back==1 && stats.leftHanded==0);
    check(output.size()==4 && output[0].flags==0 && output[1].flags==0 && output[3].flags==0);
    check(output[2].flags==(sampleValid|sampleOpposed|sampleBack|sampleFar));
    check(std::abs(output[2].distanceMm-10)<1.e-6 && stats.maxRoundTrip<1.e-5);
    for(int i=0; i<3; ++i)
        check(std::abs(output[2].direction[i] - (i==2 ? -1 : 1)/std::sqrt(3.))<1.e-6);
    opts.deviationMm=10;
    opts.invertGreen=true;
    check(run().beyond==0 && output[2].direction[1]<0);
    opts.invertGreen=false;
    b = axis(-.6f,-.8f,0);
    check(run().leftHanded==1 && output[2].direction[1]<0 && output[2].direction[2]<0);
    b = axis(1,0,0);
    rejected(run,"basis at receiver triangle 0");
    t = {1,0,0, -1,0,0, -1,0,0};
    b = {0,1,0, 0,-1,0, 0,-1,0};
    rejected(run,"pixel (0,1)");
    t = axis(1,0,0);
    b = axis(0,1,0);
    high = {0,0,1, 0,0,-1, 0,0,-1};
    rejected(run,"Vanishing");
    high = axis(0,0,1);
    n.pop_back();
    rejected(run,"corner count");
    n = axis(0,0,1);
    b[1]=std::numeric_limits<float>::quiet_NaN();
    rejected(run,"bitangent");
    b = axis(0,1,0);
    source[3]=0;
    rejected(run,"Collapsed");
    source[3]=1;
    output.clear();
    rejected([&] {
        bakePose(image,input,target,opts,collect,[&]{ if(output.size()==2) throw std::runtime_error("cancel"); });
    },"cancel");
    check(output.size()==2);
    opts.blockRows=0;
    rejected(run,"row count");
    std::cout << "Verified signed TBN, exact inverse, geometry masks, failure locations and cancellation.\n";
}
