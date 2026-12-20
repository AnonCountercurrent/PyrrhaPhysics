#include "support.h"

#include <fstream>
#include <iomanip>
#include <iostream>
#include <string_view>

namespace
{
using namespace test_support;

double ramp(double t, double begin, double end)
{
    return std::clamp((t - begin) / (end - begin), 0.0, 1.0);
}

double grip(double t)
{
    return ramp(t, 0.05, 0.1) * (1 - ramp(t, 0.45, 0.5));
}

double aimY(double t)
{
    return 0.3 + 0.12 * ramp(t, 0.15, 0.3);
}

void uniform(DriveField& field, const physics::Sheet& sheet, double t, std::wstring_view mode)
{
    const double strength = mode == L"off" ? 0 : grip(t);
    const double y = mode == L"moving" ? 0.3 + 0.6 * t
                     : aimY(t) + (mode == L"away" && t >= 0.5 ? 20.0 : 0.0);
    const double weight = mode == L"light" ? 0.25 : 1.0;
    for(std::size_t i = 0; i < field.size(); ++i)
    {
        double x = sheet.rest[3*i], z = sheet.rest[3*i+2];
        if(mode == L"mix")
        {
            field[i].add(0.5, strength, {x, y-0.02, z});
            field[i].add(0.5, strength, {x, y+0.02, z});
        }
        else field[i].add(weight, strength, {x, y, z});
    }
}

void twoHands(DriveField& field, const physics::Sheet& sheet, double t, int rows)
{
    for(std::size_t i = 0; i < field.size(); ++i)
    {
        const int x = int(i % 17), z = int(i / 17);
        const int width = rows + 2;
        if(z < 21 - rows || (x >= width && x < 17 - width)) continue;
        const bool left = x < width;
        const double strength = left ? 1 - ramp(t, 0.35, 0.4) : 1;
        const double angle = (left ? 0.65 : 0.8) * ramp(t, 0, 0.3);
        const double r = sheet.rest[3*i+2];
        field[i].add(1, strength, {sheet.rest[3*i], 0.3-r*std::sin(angle), r*std::cos(angle)});
    }
    // A conflicting drive must never move a hard world pin.
    field[0].add(1, 1, {1, 1, 1});
}
}

int wmain(int argc, wchar_t** argv)
{
    if(argc != 5 && argc != 7) return 1;
    try
    {
        const auto modules = fs::absolute(argv[1]), root = fs::absolute(argv[2]);
        const std::wstring mode = argv[3];
        const int hz = std::stoi(argv[4]);
        if(!fs::create_directories(root)) throw std::runtime_error("Use an empty drive directory");
        const bool dual = mode == L"pair";
        auto sheet = dual ? cloth() : panel(7, 7, 0.02, 0, 0, 0.3);
        const int rows = argc == 7 ? std::stoi(argv[6]) : 2;
        if(argc == 7) sheet.driveFrequency = std::stod(argv[5]);
        const double dt = 1.0 / hz;
        Drive drive;
        if(mode != L"free")
            drive = [&](int step, DriveField& field) {
                if(dual) twoHands(field, sheet, step * dt, rows);
                else uniform(field, sheet, step * dt, mode);
            };
        auto file = std::ofstream(root / "drive.csv");
        file.exceptions(std::ios::failbit | std::ios::badbit);
        file << "step,seconds,newton,active,max_error_m,y_m,v_mps,left_m,right_m,pin_error_m\n";
        double previous = sheet.rest[1];
        physics::simulate(modules, root / "engine", sheet, dt, hz * 3 / 4,
            [&](const physics::Step& step, const Positions& points) {
                double maxError = 0;
                int active = 0;
                for(std::size_t i = 0; i < step.goals.size(); ++i)
                {
                    auto& goal = step.goals[i];
                    if(!goal.influence) continue;
                    ++active;
                    double delta2 = 0;
                    for(int k = 0; k < 3; ++k)
                    {
                        double d = points[i*3+k] - goal.position[k];
                        delta2 += d*d;
                    }
                    maxError = std::max(maxError, std::sqrt(delta2));
                }
                const double y = points[3 * (points.size() / 6) + 1];
                auto error = dual ? std::abs(points[1] - sheet.rest[1]) : 0;
                file << step.index << ',' << std::setprecision(12) << step.seconds << ','
                     << step.iterations << ',' << active << ',' << maxError << ','
                     << y << ',' << (y-previous)/dt << ','
                     << points[points.size() - (dual ? 51 : 21) + 1] << ','
                     << points[points.size()-2] << ',' << error << std::endl;
                previous = y;
            }, {}, {}, drive);
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
