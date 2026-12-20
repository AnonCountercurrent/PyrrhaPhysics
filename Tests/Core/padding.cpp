#include <pyrrha/bake.h>

#include <cmath>
#include <iostream>
#include <set>
#include <stdexcept>

using namespace pyrrha;
namespace
{
void check(bool valid)
{
    if(!valid) throw std::runtime_error("Unexpected nearest texel");
}

std::vector<BakedTexel> bake(const MaterialRaster& grid, const Indices& tri, const Positions& points, unsigned rows)
{
    std::vector<double> xyz(points.begin(),points.end());
    Positions normals, n,t,b;
    for(auto v : tri)
    {
        normals.insert(normals.end(),{float(v+1),float(v%2),1});
        n.insert(n.end(),{0,0,1});
        t.insert(t.end(),{1,0,0});
        b.insert(b.end(),{0,1,0});
    }
    BakeOptions opts;
    opts.blockRows=rows;
    opts.invertGreen=true;
    std::vector<BakedTexel> image;
    auto stats=bakePose(grid,{xyz,tri,normals},{{xyz,tri,n},t,b},opts,[&](auto first,const auto& block) {
        check(first*grid.width()==image.size());
        image.insert(image.end(),block.begin(),block.end());
    });
    check(stats.covered==grid.stats().covered && stats.padding.filled==grid.padding().filled);
    check(!stats.back && !stats.beyond && !stats.opposed && !stats.maxDistanceMm);
    return image;
}

void verify(MaterialRaster& grid, const Indices& tri, const Positions& points, int r)
{
    grid.setPadding(r);
    const int width=grid.width();
    auto image=bake(grid,tri,points,3), second=bake(grid,tri,points,64);
    int filled=0,contested=0;
    for(int i=0; i<int(image.size()); ++i)
    {
        check(image[i].flags==second[i].flags && image[i].direction==second[i].direction);
        if(grid.pixels()[i].valid())
        {
            check(grid.donor(i)==Texel::empty && image[i].flags==sampleValid);
            continue;
        }
        std::set<unsigned> islands;
        unsigned nearest=Texel::empty;
        int distance=r*r+1;
        for(int j=0; j<int(image.size()); ++j)
        {
            if(!grid.pixels()[j].valid()) continue;
            int dx=i%width-j%width, dy=i/width-j/width;
            int d=dx*dx+dy*dy;
            if(d>r*r) continue;
            auto face=grid.pixels()[j].triangle;
            islands.insert(grid.islands()[grid.map().cells()[face].receiver]);
            if(d<distance) { distance=d; nearest=j; }
        }
        check(grid.donor(i)==nearest);
        if(nearest==Texel::empty)
            check(image[i].flags==0 && image[i].direction[2]==1);
        else
        {
            check(image[i].flags==samplePadded && image[i].direction==image[nearest].direction);
            ++filled;
        }
        contested+=islands.size()>1;
    }
    check(grid.padding().filled==filled && grid.padding().contested==contested);
    if(r==64) check(contested==filled && filled>0);
}
}

int main()
{
    Positions p{0,0,0, 1,0,0, 0,1,0, 1,1,0};
    Indices tri{0,1,2, 1,3,2};
    SurfaceView mesh{p,tri};
    MaterialMap map(mesh,mesh,{1});
    const Indices ids{0,1,2, 3,4,5};
    const Positions uv{0,.1f,.4f,.1f,.4f,.9f, 1,.1f,.6f,.1f,.6f,.9f};
    MaterialRaster grid(map,{tri,uv,ids},25,15);
    check(grid.stats().islands==2 && grid.stats().mirrored==1);
    for(int r : {0,1,2,4,8,64}) verify(grid,tri,p,r);
    const auto old=grid.padding();
    try { grid.setPadding(65); check(false); } catch(const std::invalid_argument&) {}
    int calls=0;
    try { grid.setPadding(1,[&]{ if(++calls==3) throw 1; }); check(false); }
    catch(int) { check(grid.padding().radius==old.radius && grid.padding().filled==old.filled); }
    verify(grid,tri,p,0);
    std::cout << "Verified Euclidean padding, seams, ties, limits and unchanged true coverage.\n";
}
