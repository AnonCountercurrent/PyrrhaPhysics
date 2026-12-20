#include <pyrrha/wrap_check.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

namespace
{
void expect(bool ok, const char* why)
{
    if(!ok) throw std::runtime_error(why);
}

const Indices tri{0,1,2}, reverse{0,2,1};
const Positions floorMesh{-1,-1,0, 1,-1,0, 0,1,0};
const Positions patch{-0.01f,0,0, 0.01f,0,0, 0,0.01f,0};

Positions shifted(Positions p, float z)
{
    for(std::size_t i = 2; i < p.size(); i += 3) p[i] += z;
    return p;
}

void plane()
{
    const std::vector<WrapObstacle> floor{{{floorMesh,tri},0.001}};
    auto high = shifted(patch,0.002f);
    auto low = shifted(patch,0.0002f);
    auto none = checkWrap({high,tri},{});
    expect(none.state == WrapState::unchecked && none.output.empty(),"Missing obstacles");
    for(double limit : {0.,0.002})
    {
        auto a = checkWrap({high,tri},floor,{limit});
        expect(a.state == WrapState::clear && a.output == high && a.passes == 0,"Safe frame changed");
    }
    auto b = checkWrap({low,tri},floor);
    expect(b.state == WrapState::tooClose && b.output.empty(),"Unverified shallow gap");
    auto c = checkWrap({low,tri},floor,{0.003});
    expect(c.state == WrapState::adjusted && c.after[0].distance >= 0.001 &&
           c.displacement.distance < 0.00081 && c.passes == 1,"Unexpected correction");
    expect(checkWrap({c.output,tri},floor,{0.003}).output == c.output,"Idempotence");
    auto limited = checkWrap({low,tri},floor,{0.0003});
    expect(limited.state == WrapState::limit && limited.output.empty(),"Leaked a truncated result");
    auto locked = checkWrap({low,tri},floor,{0.002,{1}});
    expect(locked.state == WrapState::locked && locked.output.empty(),"Locked point moved");

    auto tilt = shifted(patch,0.003f);
    tilt[2] = -0.003f;
    auto crossing = checkWrap({tilt,tri},floor);
    expect(crossing.state == WrapState::intersection && crossing.output.empty(),"Missed edge");
    expect(pinDistance(tilt,{0,1,2},floor.front().mesh).distance > 0.002,"Vertices too close");
    auto corrected = checkWrap({tilt,tri},floor,{0.005,{1,2}});
    expect(corrected.state == WrapState::adjusted &&
           surfaceDistance({corrected.output,tri},floor.front().mesh).distance >= 0.001,
           "Intersection not removed");
    expect(std::equal(tilt.begin()+3,tilt.end(),corrected.output.begin()+3),"Other vertices changed");
}

void narrow()
{
    auto upper = shifted(floorMesh,0.0015f);
    auto low = shifted(patch,0.0006f);
    std::vector<WrapObstacle> channel{{{floorMesh,tri},0.001},{{upper,reverse},0.001}};
    auto blocked = checkWrap({low,tri},channel,{0.004,{},8});
    expect(blocked.state == WrapState::stalled && blocked.output.empty(),"Impossible channel");
    upper = shifted(floorMesh,0.0025f);
    auto clear = checkWrap({low,tri},channel,{0.004});
    expect(clear.state == WrapState::adjusted && clear.after.size() == 2 &&
           clear.after[0].distance >= 0.001 && clear.after[1].distance >= 0.001,
           "Did not recheck both surfaces");

    // The correction would flatten a strip that is nearly perpendicular
    // to the plane. Reject the frame and leave the source unchanged.
    Positions thin{0,0,0.0004f, 0.01f,0,0.0004f, 0,0.00001f,0.0009f};
    auto bad = checkWrap({thin,tri},channel,{0.003});
    expect(bad.state == WrapState::deformation && bad.damagedFace && bad.output.empty(),
           "Destructive correction was published");
}

void malformed()
{
    auto refused = [&](WrapRepair repair, double gap = 0.001, const Indices& faces = tri) {
        try { checkWrap({patch,faces},{{{floorMesh,tri},gap}},repair); }
        catch(const std::invalid_argument&) { return; }
        catch(const std::runtime_error& e)
        {
            if(std::string(e.what()) == "Repeated triangle index") return;
            throw;
        }
        throw std::runtime_error("Incorrect repair accepted");
    };
    refused({-1});
    refused({0.001,{3}});
    refused({0.001,{1,1}});
    refused({0.001,{},0});
    refused({0.001,{},129});
    refused({},0.001,{0,1,1});
    refused({},0);
    refused({},std::numeric_limits<double>::infinity());
}
}

int main()
try
{
    plane();
    narrow();
    malformed();
    std::cout << "Clearance inspection, limits, locks and infeasible repairs verified\n";
    return 0;
}
catch(const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
