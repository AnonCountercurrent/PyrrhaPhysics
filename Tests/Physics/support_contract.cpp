#include "support.h"
#include <iostream>

int main()
{
    using namespace test_support;
    try
    {
        auto fabric = cloth(), base = tray();
        validateSurface(fabric.rest, fabric.triangles);
        validateSurface(base.rest, base.triangles);
        if(firstConflict(fabric, Mode::lift) != -1 || firstConflict(fabric, Mode::fixed) != -1)
            return 1;
        auto conflict = firstConflict(fabric, Mode::impossible);
        if(conflict < 24 || conflict > 40) return 2;
        for(int step = 0; step <= steps; ++step)
        {
            auto target = targetAt(base, Mode::lift, step);
            auto sample = measure(fabric, fabric.rest, base, target, target);
            if(std::abs(sample.target.distance - sample.signedHeight) > 1e-8 ||
               sample.tracking.distance != 0 || sample.proxy.distance < 0.0249) return 3;
        }
        auto draped = fabric.rest;
        draped[3*348+1] = 0.217f;
        auto sample = measure(fabric, draped, base, base.rest, base.rest);
        if(sample.lowestPoint != 348 || sample.signedHeight >= 0 || sample.target.distance != 0)
            return 4;
        std::cout << "conflict_step=" << conflict << " signed_height=" << sample.signedHeight << '\n';
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 5; }
}
