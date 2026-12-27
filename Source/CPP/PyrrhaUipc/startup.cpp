#include "startup.h"
#include <pyrrha/stability.h>

#include <Eigen/Geometry>
#include <algorithm>
#include <iomanip>
#include <numeric>

namespace pyrrha::physics
{
Startup::Startup(const Sheet& input, const fs::path& path, double interval, double acceleration)
    : sheet(input), file(path), dt(interval), gravity(acceleration),
      mass(sheet.rest.size()/3,0), last(mass.size()), fixed(mass.size())
{
    file.exceptions(std::ios::badbit | std::ios::failbit);
    file << "step,free_p95_m,free_max_m,vertex,com_y_offset_m,max_speed_m_s,"
            "kinetic_J,non_gravity_y_N\n" << std::setprecision(12);
    for(auto i : sheet.fixed) fixed.at(i) = true;
    for(std::size_t i = 0; i < last.size(); ++i)
        last[i] = Eigen::Vector3f(sheet.rest.data()+3*i).cast<double>();
    for(std::size_t t = 0; t < sheet.triangles.size(); t += 3)
    {
        auto a = sheet.triangles[t], b = sheet.triangles[t+1], c = sheet.triangles[t+2];
        double m = sheet.density * sheet.radius / 3 *
                   (last[b]-last[a]).cross(last[c]-last[a]).norm();
        mass[a] += m;
        mass[b] += m;
        mass[c] += m;
    }
    offsets.reserve(last.size());
    totalMass = std::accumulate(mass.begin(),mass.end(),0.0);
}

Startup::Point Startup::sample(int step, std::span<const Point> x)
{
    offsets.clear();
    double peak = 0, height = 0, speed2 = 0, energy = 0;
    std::size_t vertex = 0;
    Point next = Point::Zero();
    Point center = Point::Zero();
    for(std::size_t i = 0; i < x.size(); ++i)
    {
        Point v = (x[i]-last[i])/dt;
        const Point delta = x[i]-Eigen::Vector3f(sheet.rest.data()+3*i).cast<double>();
        last[i] = x[i];
        center += mass[i]*x[i];
        next += mass[i]*v;
        energy += 0.5*mass[i]*v.squaredNorm();
        height += mass[i]*delta.y();
        speed2 = std::max(speed2,v.squaredNorm());
        if(fixed[i]) continue;
        double d = delta.norm();
        if(offsets.empty() || d > peak) { peak = d; vertex = i; }
        offsets.push_back(d);
    }
    if(offsets.empty()) throw std::runtime_error("No movable cloth vertices");
    const double p95 = percentile95(offsets);
    double reactionY = (next.y()-momentum.y())/dt - totalMass*gravity;
    momentum = next;
    file << step << ',' << p95 << ',' << peak << ',' << vertex << ',' << height/totalMass
         << ',' << std::sqrt(speed2) << ',' << energy << ',' << reactionY << std::endl;
    return center/totalMass;
}
}
