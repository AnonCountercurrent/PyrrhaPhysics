#include <pyrrha/resolution.h>
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

namespace
{
void check(bool ok)
{
    if(!ok) throw std::runtime_error("Incorrect rest resolution");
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
    constexpr double t = 0.001;
    Positions points{0,0,0, 0.01f,0,0, 0.005f,0.0007f,0};
    auto isolated = inspectResolution(points, {0,1,2}, t);
    check(!std::isfinite(isolated.minimum) && isolated.conflicts.empty());
    points.insert(points.end(), {0.005f,-0.01f,0});
    const Indices across{0,1,2, 1,0,3};
    const Indices beside{1,2,0, 2,1,3};
    for(auto tris : {across, beside})
    {
        auto report = inspectResolution(points, tris, t);
        check(report.worst==0 && std::abs(report.minimum-0.0007)<1e-10);
        check(report.conflicts==Indices{0} && report.borderline==0);
        rejected([&]{ report.requireClear(); }, "at face 0");
        validateRest(points, tris, t, false);
        rejected([&]{ validateRest(points, tris, t, true); }, "self-contact");
    }
    auto good = inspectResolution(points, across, 0.0006);
    good.requireClear();
    points[7] = 0.001f;
    auto near = inspectResolution(points, across, t);
    check(near.borderline==1 && near.conflicts.empty());
    points[7] = 0.0f;
    rejected([&]{ validateRest(points, across, t, false); }, "Degenerate");
    points[7] = 0.0007f;
    rejected([&]{ inspectResolution(points, across, 0); }, "thickness");
    rejected([&]{ inspectResolution(points, {0,1,2, 1,0,1}, t); }, "Repeated");
    rejected([&]{ inspectResolution(points, {0,1,2, 1,0,4}, t); }, "range");
    rejected([&]{ inspectResolution(points, {0,1,2, 0,1,3}, t); }, "orientation");
    // The shortest altitude, not the shortest edge or height along a fixed axis.
    Positions square{0,0,0, .0012f,0,0, 0,0,.0012f, .0012f,0,.0012f};
    auto two = inspectResolution(square, {0,1,2, 1,3,2}, t);
    check(two.conflicts==Indices{0,1} && std::abs(two.minimum-0.0012/std::sqrt(2.0))<1e-10);
    std::cout << "Checked local PT/EE bounds, disabled contact, ties and isolated faces.\n";
}
