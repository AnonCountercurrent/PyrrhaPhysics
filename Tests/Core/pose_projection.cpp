#include <pyrrha/pose_fit.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace
{
using namespace pyrrha;

void require(bool ok, const char* what)
{
    if (!ok) throw std::runtime_error(what);
}

template <class F> void rejected(F operation)
{
    try
    {
        operation();
    }
    catch (const std::exception&)
    {
        return;
    }
    throw std::runtime_error("Expected a rejected pose");
}

Positions layer(float z)
{
    return {0.f, 0.f, z, .04f, 0.f, z, 0.f, .04f, z};
}

void test()
{
    const Indices face{0, 1, 2};
    const Positions low = layer(.01f), floor = layer(0), cap = layer(.05f), free = layer(.015f);
    const SurfaceView skin{low, face};
    const std::vector<SurfaceView> bodies{{floor, face}, {cap, face}};
    GuardSettings limits;
    auto raw = projectPose(skin, low, free, {}, limits);
    require(!raw.adjusted() && raw.steps == 0 && raw.correction.distance == 0 && raw.positions == free &&
                std::isinf(raw.final.self.distance) && raw.candidate.obstacles.empty(),
            "Free candidate");
    raw = projectPose(skin, low, free, bodies, limits);
    require(!raw.adjusted() && raw.positions == free && raw.final.obstacles.size() == 2, "Two bodies");
    auto hit = low;
    hit[2] = -.006f;
    int checkpoints = 0;
    auto fixed = projectPose(skin, low, hit, bodies, limits, [&] { ++checkpoints; });
    require(fixed.adjusted() && fixed.firstViolation.find("obstacle 0") != std::string::npos &&
                fixed.initial.obstacles[0].distance > .0099 && fixed.candidate.obstacles[0].distance == 0 &&
                fixed.final.obstacles[0].distance >= limits.clearance &&
                fixed.final.obstacles[1].distance > .02 &&
                fixed.positions == projectPose(skin, low, hit, bodies, limits).positions &&
                fixed.steps > 0 && fixed.correction.distance > .006,
            "Obstacle correction");
    require(checkpoints > 12, "Missing search checkpoints");
    for (int stop : {1, checkpoints / 2, checkpoints})
    {
        int visits = 0;
        bool caught = false;
        try
        {
            projectPose(skin, low, hit, bodies, limits, [&] {
                if (++visits == stop) throw std::runtime_error("cancelled by caller");
            });
        }
        catch (const std::runtime_error& e)
        {
            caught = std::string(e.what()) == "cancelled by caller";
        }
        require(caught && visits == stop, "Lost cancellation");
    }
    require(low == layer(.01f) && hit[2] == -.006f, "Modified inputs");
    limits.locked = {0};
    auto lock = projectPose(skin, low, free, bodies, limits);
    require(lock.adjusted() && lock.positions[2] == low[2] && lock.final.movement > 0., "Selective lock");
    limits.locked = {0, 1, 2};
    auto pinned = projectPose(skin, low, free, bodies, limits);
    require(pinned.adjusted() && pinned.positions == low && pinned.steps == 0, "All vertices locked");
    limits.locked = {1, 1};
    rejected([&] { projectPose(skin, low, free, bodies, limits); });
    limits = {};
    limits.budget = .0001;
    auto shortMove = projectPose(skin, low, free, bodies, limits);
    require(shortMove.adjusted() && shortMove.final.movement <= limits.budget &&
                shortMove.candidate.movement > .0049,
            "Budget violation");
    limits = {};
    auto turned = low;
    std::swap(turned[3], turned[6]);
    std::swap(turned[4], turned[7]);
    auto shape = projectPose(skin, low, turned, bodies, limits);
    require(shape.adjusted() && shape.candidate.minimumProjectedArea < 0 &&
                shape.final.minimumProjectedArea >= limits.projectedArea,
            "Opposing face");
    const Indices faces{0, 1, 2, 3, 4, 5};
    auto sheets = low;
    sheets.insert(sheets.end(), cap.begin(), cap.end());
    auto overlap = sheets;
    std::copy(low.begin(), low.end(), overlap.begin() + low.size());
    auto self = projectPose({sheets, faces}, sheets, overlap, {}, limits);
    require(self.adjusted() && self.candidate.self.distance == 0 &&
                self.final.self.distance >= limits.clearance,
            "Self repair");
    rejected([&] { projectPose({overlap, faces}, sheets, sheets, {}, limits); });
    const auto close = layer(.0003f);
    rejected([&] { projectPose({close, face}, low, free, bodies, limits); });
    rejected([&] { projectPose(skin, low, {}, bodies, limits); });
    rejected([&] { projectPose(skin, low, Positions(9), bodies, limits); });
    auto nan = free;
    nan[3] = std::numeric_limits<float>::quiet_NaN();
    rejected([&] { projectPose(skin, low, nan, bodies, limits); });
    limits.clearance = -.001;
    rejected([&] { projectPose(skin, low, free, bodies, limits); });
}
}

int main()
try
{
    test();
    std::cout << "Static candidate validation and projection passed.\n";
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
