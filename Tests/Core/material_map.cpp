#include <pyrrha/material_map.h>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

namespace
{
void check(bool ok)
{
    if(!ok) throw std::runtime_error("Incorrect material map");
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
    // Two folded triangles with a subdivided shared edge and two different
    // local split patterns. Receiver and source use different vertex orders.
    const Positions low{0,0,0, 1,0,0, 0,1,0, 0,0,1};
    const Indices faces{0,1,2, 1,0,3};
    const Positions fine{0,0,1, 0,1,0, 1,0,0, 0,0,0, 0.5f,0,0, 0,0.5f,0};
    const Indices cells{4,3,0, 3,4,5, 2,4,0, 1,5,4, 4,2,1};
    const SurfaceView target{low,faces}, source{fine,cells};
    MaterialMap m(source,target,{2});
    check(m.anchors()==Indices{3,2,1,0} && m.cells().size()==5);
    check(m.cells()[0].receiver==1 && m.cells()[1].receiver==0);
    check(m.cells()[0].corners[0].u==1 && m.cells()[0].corners[0].v==0);
    check(m.maxError()==0 && m.sourceHash()==topologyHash(6,cells));
    check(m.receiverHash()==topologyHash(4,faces));
    check(MaterialMap(target,target,{1}).anchors()==Indices{0,1,2,3});
    rejected([&]{ MaterialMap test(source,target,{0}); }, "grid");
    rejected([&]{ MaterialMap test(source,target,{3}); }, "No matching");
    rejected([&]{ MaterialMap test(source,target,{2,.25}); }, "tolerance");
    auto wrong = fine;
    wrong[12] += 0.001f;
    rejected([&]{ MaterialMap test({wrong,cells},target,{2}); }, "No matching");
    auto flipped = cells;
    for(size_t i=0; i<flipped.size(); i+=3) std::swap(flipped[i],flipped[i+1]);
    rejected([&]{ MaterialMap test({fine,flipped},target,{2}); }, "Reversed");
    auto missing = cells;
    missing.resize(12);
    rejected([&]{ MaterialMap test({fine,missing},target,{2}); }, "coverage");
    auto broken = fine;
    broken.insert(broken.end(), {.5f,0,0});
    // Distinct vertices on the two sides of a seam.
    broken.insert(broken.end(), {0,0,0, 1,0,0});
    const Indices separated{6,7,0, 3,4,5, 8,6,0, 1,5,4, 4,2,1};
    rejected([&]{ MaterialMap test({broken,separated},target,{2}); }, "Multiple anchors");
    auto doubleLayer = low;
    doubleLayer.insert(doubleLayer.end(), {0,0,1.e-7f, 1,0,1.e-7f, 0,1,1.e-7f});
    auto doubled = faces;
    doubled.insert(doubled.end(), {4,6,5});
    rejected([&]{ MaterialMap test(source,{doubleLayer,doubled},{2}); }, "Ambiguous");
    rejected([&]{ MaterialMap test(source,target,{2},[]{ throw std::runtime_error("cancel"); }); }, "cancel");
    std::cout << "Verified folded material map, transition edges, missing and ambiguous coverage.\n";
}
