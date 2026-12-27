#include <pyrrha/sag_support.h>
#include <iostream>
#include <stdexcept>

namespace
{
using namespace pyrrha;

void check(bool ok)
{
    if(!ok) throw std::runtime_error("Unexpected initial support");
}

void near(double a, double b, double tolerance = 1e-8)
{
    check(std::isfinite(a) && std::abs(a-b) < tolerance);
}

template<class F>
void reject(F f)
{
    try { f(); } catch(const std::invalid_argument&) { return; }
    throw std::runtime_error("Expected an unsupported start");
}

void run()
{
    const Indices face{0,1,2}, none;
    Positions cloth{0,.00149f,0, 1,.00149f,0, 0,.00149f,1};
    const Positions plane{-1,0,-1, 4,0,-1, -1,0,4};
    SupportSheet sheet{{cloth,face},none,.0005,200.,-9.81};
    SupportBody tray{{plane,face},.0005};
    const auto report = inspectSupport(sheet,{tray});
    report.requireBalanced();
    check(report.parts.size()==1 && report.normals.size()==3 && report.partAt==Indices({0,0,0}));
    const auto& part = report.parts[0];
    near(part.mass,.1);
    near(part.center[0],1./3);
    near(part.residual,0);
    for(const auto& c : report.normals)
    {
        near(c.pressure,.981/3);
        near(c.normal[1],1);
    }
    // Duplicate contact directions may share the reaction.
    auto pair = inspectSupport(sheet,{tray,tray});
    pair.requireBalanced();
    check(pair.normals.size()==6);
    for(const auto& c : pair.normals) near(c.pressure,.981/6);
    reject([&]{inspectSupport(sheet,{}).requireBalanced();});
    auto floating = tray;
    floating.supported = false;
    reject([&]{inspectSupport(sheet,{floating}).requireBalanced();});
    sheet.gravityY = 9.81;
    reject([&]{inspectSupport(sheet,{tray}).requireBalanced();});
    sheet.gravityY = 0;
    inspectSupport(sheet,{}).requireBalanced();
    sheet.gravityY = -9.81;

    // Equal and outside the activation range are distinct cases.
    SupportBody contact{{plane,face},double(cloth[1])-sheet.radius};
    reject([&]{inspectSupport(sheet,{contact});});
    auto far = tray;
    far.radius = .0004;
    check(inspectSupport(sheet,{far}).normals.empty());
    // A single pin can balance force but cannot counter this torque.
    Indices pins{0};
    SupportSheet pinned{{cloth,face},pins,.0005,200.,-9.81};
    reject([&]{inspectSupport(pinned,{}).requireBalanced();});
    auto mix = inspectSupport(pinned,{tray});
    mix.requireBalanced();
    check(mix.normals.size()==2 && mix.parts[0].pins==1);
    near(mix.parts[0].fixedReaction[1],.981/3);
    // A goal at F0 exerts no force. Move each one above its vertex.
    DriveField goals(3);
    for(int i = 0; i < 3; ++i)
        goals[i].add(1,1,{cloth[3*i],cloth[3*i+1],cloth[3*i+2]});
    reject([&]{inspectSupport(sheet,{},goals).requireBalanced();});
    for(auto& g : goals.points) g.position[1] += 20./(960.*960.);
    reject([&]{inspectSupport(sheet,{tray},goals).requireBalanced();});
    goals.points.pop_back();
    reject([&]{inspectSupport(sheet,{tray},goals);});

    // Interleave two islands to exercise representative / owner mapping.
    const Positions split{0,.00149f,0, 0,1,0, 1,.00149f,0, 0,1,1, 0,.00149f,1, 1,1,0};
    const Indices triangles{4,2,0, 3,5,1};
    auto pieces = inspectSupport({{split,triangles},none,.0005,200.,-9.81},{tray});
    check(pieces.parts.size()==2 && pieces.parts[0].balanced && !pieces.parts[1].balanced);
    check(pieces.parts[1].first==1 && pieces.partAt==Indices({0,1,0,1,0,1}));
    reject([&]{pieces.requireBalanced();});
    reject([&]{inspectSupport(sheet,{tray},{},[]{throw std::invalid_argument("cancel");});});
}
}

int main()
{
    try { run(); }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
