#include <pyrrha/grip_track.h>

#include <cmath>
#include <iostream>
#include <stdexcept>
#include <string>

using namespace pyrrha;

namespace
{
void expect(bool condition)
{
    if(!condition) throw std::runtime_error("Unexpected grip measurement");
}

void close(double value, double expected)
{
    expect(std::isfinite(value) && std::abs(value-expected) < 2.e-8);
}

const Positions flat{-1,-1,0, 1,-1,0, 1,1,0, -1,1,0};
const Indices split{0,1,2, 2,3,0};
const ContactFrame plane{flat,flat};

void relativeMotion()
{
    GripTrack path({0},split,.001,.0005);
    auto first = path.observe({0,0,.001f},plane).at(0);
    expect(first.segment==1 && !first.motion && !first.ambiguous);
    auto next = path.observe({.002f,0,.001f},plane).at(0);
    close(next.motion.value().path,.002);
    auto back = path.observe({.001f,0,.001f},plane).at(0);
    close(back.motion.value().net[0],.001);
    close(back.motion.value().increment[0],-.001);
    close(back.motion.value().path,.003);
    auto away = path.observe({.003f,0,.01f},plane).at(0);
    expect(!away.segment && !away.motion && std::string(away.status)=="away");
    auto again = path.observe({-.003f,0,.001f},plane).at(0);
    expect(again.segment==2 && !again.motion && std::string(again.status)=="restart");
    auto across = path.observe({.003f,0,.001f},plane).at(0);
    close(across.motion.value().path,.006);
    auto flip = path.observe({.004f,0,-.001f},plane).at(0);
    expect(!flip.motion && flip.segment==3 && std::string(flip.status)=="flip");
}

void rigidMotion()
{
    GripTrack moving({0},split,.001,.0005);
    moving.observe({.125f,0,.001f},plane);
    auto shifted = plane;
    for(int i=0;i<12;i+=3)
    {
        shifted.observed[i] += .25f;
        shifted.observed[i+2] += .125f;
    }
    auto drift = moving.observe({.375f,0,.126f},shifted).at(0);
    close(drift.motion.value().path,0);
    close(drift.normal.value(),.125);
    close(drift.tangent.value(),.25);
    close(drift.gap,0);
    close(drift.targetGap,.125);
    // A quarter turn in plane followed by a tilt around x.
    auto rotate=[](float* p) {
        const auto x=p[0],y=p[1],z=p[2];
        p[0]=-y; p[1]=.8f*x-.6f*z; p[2]=.6f*x+.8f*z;
    };
    GripTrack rotation({0},split,.001,.0005);
    Positions p{.125f,.25f,.001f};
    rotation.observe(p,plane);
    auto surface=flat;
    for(int i=0;i<12;i+=3) rotate(&surface[i]);
    rotate(p.data());
    auto rotated = rotation.observe(p,{surface,surface}).at(0);
    close(rotated.motion.value().path,0);
    close(rotated.normal.value(),0);
}

void uncertain()
{
    Positions crease{0,-1,0, 0,1,0, 1,0,0, 0,0,1};
    GripTrack folded({0},{0,1,2,1,0,3},.001,.0005);
    auto tie=folded.observe({.001f,0,.001f},{crease,crease}).at(0);
    expect(tie.ambiguous && !tie.normal && !tie.tangent && !tie.motion && !tie.segment);
    close(tie.gap,0);
    GripTrack collapsed({0},{0,1,2},.001,.0005);
    Positions line{-1,0,0, 0,0,0, 1,0,0};
    auto bad=collapsed.observe({.25f,0,.001f},{line,line}).at(0);
    expect(!bad.motion && !bad.normal && std::string(bad.status)=="degenerate");
    close(bad.gap,0);
    GripTrack grazing({0},split,.001,.0005);
    auto edge=grazing.observe({1.001f,0,0},plane).at(0);
    expect(!edge.normal && !edge.segment && std::string(edge.status)=="grazing");
    GripTrack disjoint({0},{0,1,2,3,4,5},.001,.0005);
    Positions two{-2,0,0,-1,0,0,-2,1,0, 1,0,0,2,0,0,1,1,0};
    disjoint.observe({-1.5f,.25f,.001f},{two,two});
    auto other=disjoint.observe({1.25f,.25f,.001f},{two,two}).at(0);
    expect(other.segment==2 && !other.motion && std::string(other.status)=="nonadjacent");
}
}

int main()
{
    try
    {
        relativeMotion();
        rigidMotion();
        uncertain();
    }
    catch(const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
