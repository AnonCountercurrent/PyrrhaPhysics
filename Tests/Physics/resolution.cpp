// Bypass the Worker check and exercise the actual backend in a fresh process.
#include "simulate.h"
#include <pyrrha/resolution.h>
#include <pyrrha/clearance.h>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

int wmain(int argc, wchar_t** argv)
{
    if(argc != 4) return 2;
    try
    {
        const std::wstring which = argv[3];
        physics::Sheet sheet;
        physics::Environment env;
        env.selfContact = which!=L"disabled";
        env.gravityY = 0.0;
        constexpr float unit = 1.0f/1024;
        sheet.radius = unit/2;
        if(which.find(L"proxy") == 0)
        {
            sheet.rest = {0,0,.1f, 10*unit,0,.1f, 5*unit,10*unit,.1f};
            sheet.triangles = {0,1,2};
            physics::Body body;
            const float dz = which == L"proxyClear" ? unit*2 : which == L"proxyTie" ? unit : unit*.75f;
            body.mesh.rest = {0,0,0, 10*unit,0,0, 5*unit,10*unit,0,
                              unit,unit,dz, 11*unit,unit,dz, 6*unit,11*unit,dz};
            body.mesh.triangles = {0,1,2, 3,4,5};
            body.mesh.radius = sheet.radius;
            body.selfContact = which != L"proxyOff";
            if(which == L"proxyFixed")
                body.mesh.fixed = {0,1,2,3,4,5};
            else
                body.target = [rest=body.mesh.rest](int) { return rest; };
            Collider c;
            c.radius = body.mesh.radius;
            c.selfContact = body.selfContact;
            const auto check = colliderSelfCheck(IndexedSurface({body.mesh.rest, body.mesh.triangles}), c);
            std::cout << "effective=" << check.blocked() << " borderline=" << check.borderline() << std::endl;
            int steps = 0;
            physics::simulate(fs::absolute(argv[1]), fs::absolute(argv[2]), sheet, 1./120, 1,
                [&](const physics::Step&, const Positions&) { ++steps; }, {}, {body}, {}, env);
            return steps == 1 ? 0 : 2;
        }
        const float h = which==L"tie" ? unit : (which==L"clear" ? 2*unit : .75f*unit);
        sheet.rest = {0,0,0, 10*unit,0,0, 5*unit,h,0};
        sheet.triangles = {0,1,2};
        if(which!=L"isolated")
        {
            if(which==L"beside")
            {
                sheet.rest.insert(sheet.rest.end(), {10*unit,10*unit,0});
                sheet.triangles.insert(sheet.triangles.end(), {2,1,3});
            }
            else
            {
                sheet.rest.insert(sheet.rest.end(), {5*unit,-10*unit,0});
                sheet.triangles.insert(sheet.triangles.end(), {1,0,3});
            }
        }
        auto report = inspectResolution(sheet.rest, sheet.triangles, sheet.radius*2);
        std::cout << "effective=" << (env.selfContact ? report.conflicts.size() : 0)
                  << " borderline=" << report.borderline << std::endl;
        int steps = 0;
        physics::simulate(fs::absolute(argv[1]), fs::absolute(argv[2]), sheet, 1./120, 1,
            [&](const physics::Step&, const Positions&) { ++steps; }, {}, {}, {}, env);
        return steps==1 ? 0 : 2;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
