#include <pyrrha/refinement.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

namespace
{
void expect(bool ok)
{
    if(!ok) throw std::runtime_error("Unexpected refinement");
}

std::vector<Refinement> run(const RefinementMesh& m, const RefinementRequest& q)
{
    std::vector<Refinement> out;
    previewRefinement(m,q,[&](const Refinement& item){out.push_back(item);});
    return out;
}

template<class F> void reject(F f)
{
    try { f(); }
    catch(const std::invalid_argument&) { return; }
    throw std::runtime_error("Expected a rejected refinement");
}

void checks()
{
    RefinementMesh m{{0,0,0, .02f,0,0, .02f,.02f,0, 0,.02f,0},
                     {0,1,2, 2,3,0}, {0,1,2, 3,4,5},6,.001};
    RefinementRequest q;
    q.faces={0};
    auto patch=run(m,q).at(0);
    expect(patch.midpoints.size()==3 && patch.uvCount==10 && patch.uvCorners.size()==18);
    expect(patch.counts[3]==1 && patch.counts[1]==1 && patch.transitions==1);
    expect(patch.selected==Indices{0} && patch.changed==Indices({0,1}));
    expect(patch.resolution.conflicts.empty() && patch.cells.size()==6 && patch.uncovered==0);
    double total=0;
    for(const auto& cell:patch.cells)
    {
        const auto& b=cell.centroid;
        expect(cell.area>0 && std::abs(b[0]+b[1]+b[2]-1)<1.e-12);
        total+=cell.area;
    }
    expect(std::abs(total-.0004)<1.e-9);
    q.locked={{0,2}};
    auto locked=run(m,q).at(0);
    expect(locked.midpoints.size()==2 && locked.locked==1 && locked.counts[2]==1);
    expect(locked.changed==Indices{0} && locked.uvCount==8);
    q.core={0};
    reject([&]{run(m,q);});
    q.core.clear();
    q.locked.clear();
    q.boundary={{0,1},{1,2}};
    q.seeds={1};
    q.budget=4;
    auto variants=run(m,q);
    expect(variants.size()==4);
    for(auto& v:variants)
        expect(v.midpoints.size()==3 && v.budget==4 && v.coreKept);
    q.boundary={{0,2}};
    reject([&]{run(m,q);});
    q.boundary.clear();
    q.core={1};
    q.budget=2;
    reject([&]{run(m,q);});
    q={};
    q.all=true;
    q.margin=.014;
    auto narrow=run(m,q).at(0);
    expect(narrow.narrow==Indices({0,1}) && narrow.midpoints.empty());
    q.margin=.007;
    auto dense=run(m,q).at(0);
    expect(dense.excluded==5 && dense.midpoints.empty());
    q.margin=0;
    m.selfContact=false;
    m.uvCorners.clear();
    m.uvCount=0;
    auto plain=run(m,q).at(0);
    expect(plain.counts[3]==2 && plain.positions.size()==27 && plain.uvCorners.empty());
    q.all=false;
    reject([&]{run(m,q);});
    q.faces={2};
    reject([&]{run(m,q);});
    // Close in world space, disconnected in material space.
    m.positions.insert(m.positions.end(),{0,0,.0001f, .02f,0,.0001f, .02f,.02f,.0001f});
    m.triangles.insert(m.triangles.end(),{4,5,6});
    q={};
    q.seeds={1};
    q.budget=10;
    auto near=run(m,q).at(0);
    expect(near.midpoints.size()==5 && near.uncovered==1 && near.changed==Indices({0,1}));
    q.faces={0,1};
    q.core={0};
    q.budget=5;
    auto a=run(m,q),b=run(m,q);
    expect(a.size()==2 && a[1].coreKept && a[1].midpoints==b[1].midpoints);
    bool stopped=false;
    try
    {
        previewRefinement(m,q,[](const auto&){throw std::logic_error("Cancellation was ignored");},
                          []{throw 1;});
    }
    catch(int) {stopped=true;}
    expect(stopped);
}
}

int main()
{
    try { checks(); }
    catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
