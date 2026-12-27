#include <pyrrha/sag_support.h>
#include "surface_tree.h"

#include <numeric>

namespace pyrrha
{
namespace
{
using namespace geometry;
using Wrench = std::array<double,6>;
using Matrix = std::array<Wrench,6>;

struct Reaction
{
    int vertex, body;
    V normal;
    Wrench mode;
    double weight;
};

struct Island
{
    double radius = 0;
    Wrench target{};
    std::vector<Reaction> columns;
};

V closest(const Face& face, const V& v)
{
    if(face.projectsInside(v))
        return v - (face.side(v) / face.norm2) * face.normal;
    V result = face.p[0];
    for(int i = 0; i < 3; ++i)
    {
        const auto& a = face.p[i];
        auto e = face.p[(i+1)%3] - a;
        auto q = a + std::clamp(dot(e, v - a) / squared(e), 0.0, 1.0) * e;
        if(squared(q - v) < squared(result - v)) result = q;
    }
    return result;
}

Wrench wrench(const V& v, const V& center, double radius, const V& force)
{
    auto moment = cross(v-center,force);
    return {force[0],force[1],force[2],moment[0]/radius,moment[1]/radius,moment[2]/radius};
}

double product(const Wrench& a, const Wrench& b)
{
    return std::inner_product(a.begin(),a.end(),b.begin(),0.0);
}

// The tangent is a sum of outer products. Add a small diagonal to keep
// redundant rigid modes well defined, then solve the six by six system.
bool newtonStep(Matrix& k, const Wrench& gradient, Wrench& dx)
{
    double trace = 0;
    for(int i = 0; i < 6; ++i) trace += k[i][i];
    if(!(trace > 0) || !std::isfinite(trace)) return false;
    for(int i = 0; i < 6; ++i)
    {
        dx[i] = -gradient[i];
        k[i][i] += trace * 1e-11;
        for(int j = 0; j <= i; ++j)
        {
            for(int l = 0; l < j; ++l) k[i][j] -= k[i][l]*k[j][l];
            if(j == i)
            {
                if(!(k[i][i] > 0)) return false;
                k[i][i] = std::sqrt(k[i][i]);
                dx[i] /= k[i][i];
            }
            else
            {
                k[i][j] /= k[j][j];
                dx[i] -= k[i][j]*dx[j];
            }
        }
    }
    for(int i = 5; i >= 0; --i)
    {
        for(int j = i+1; j < 6; ++j) dx[i] -= k[j][i]*dx[j];
        dx[i] /= k[i][i];
    }
    return true;
}

// Dual of min sum(p^2/w)/2 subject to Bp = target and p >= 0 for
// unilateral contacts. Pins can supply all three reaction components.
bool balance(const Island& part, Wrench& x, const Checkpoint& cancel)
{
    const auto& target = part.target;
    auto objective = [&](const Wrench& z, Wrench* gradient, Matrix* tangent) {
        double f = -product(target,z);
        if(gradient)
            for(int i = 0; i < 6; ++i) (*gradient)[i] = -target[i];
        for(const auto& c : part.columns)
        {
            double y = product(c.mode,z);
            if(c.body >= 0 && y < 0) continue;
            f += 0.5 * c.weight * y * y;
            if(gradient)
                for(int i = 0; i < 6; ++i)
                {
                    (*gradient)[i] += c.weight*y*c.mode[i];
                    for(int j = 0; j <= i; ++j)
                        (*tangent)[i][j] += c.weight*c.mode[i]*c.mode[j];
                }
        }
        return f;
    };
    for(int step = 0; step < 96; ++step)
    {
        if(cancel && step % 8 == 0) cancel();
        Matrix k{};
        Wrench r{}, dx{};
        const double f = objective(x,&r,&k);
        if(!std::isfinite(f)) break;
        if(product(r,r) <= 1e-18*product(target,target)) return true;
        if(!newtonStep(k,r,dx)) break;
        double alpha = 1;
        Wrench trial;
        const double slope = product(dx,r);
        for(int i = 0; i < 48; ++i)
        {
            for(int j = 0; j < 6; ++j) trial[j] = x[j]+alpha*dx[j];
            if(objective(trial,nullptr,nullptr) <= f+1e-4*alpha*slope) break;
            alpha *= 0.5;
        }
        x = trial;
    }
    return false;
}

void loadParts(const SupportSheet& sheet, const DriveField& goals,
               const std::vector<V>& x, SupportCheck& result)
{
    const std::size_t count = x.size();
    result.mass.assign(count,0);
    result.load.resize(count);
    Indices ids(count);
    std::iota(ids.begin(),ids.end(),0u);
    auto root = [&](std::uint32_t i) {
        while(ids[i] != i)
        {
            ids[i] = ids[ids[i]];
            i = ids[i];
        }
        return i;
    };
    const auto& faces = sheet.surface.triangles;
    for(std::size_t t = 0; t < faces.size(); t += 3)
    {
        auto a = faces[t], b = faces[t+1], c = faces[t+2];
        const double m = sheet.density * sheet.radius / 3.0
                         * std::sqrt(squared(cross(x[b]-x[a],x[c]-x[a])));
        result.mass[a] += m;
        result.mass[b] += m;
        result.mass[c] += m;
        ids[root(b)] = root(a);
        ids[root(c)] = root(a);
    }
    constexpr auto missing = std::numeric_limits<std::uint32_t>::max();
    result.partAt.assign(count,missing);
    for(std::uint32_t i = 0; i < count; ++i)
    {
        auto r = root(i);
        if(result.partAt[r] == missing)
        {
            result.partAt[r] = static_cast<std::uint32_t>(result.parts.size());
            result.parts.emplace_back().first = i;
        }
        result.partAt[i] = result.partAt[r];
        auto& part = result.parts[result.partAt[i]];
        ++part.vertices;
        part.center = part.center + result.mass[i]*x[i];
        part.mass += result.mass[i];
        result.load[i] = {0,result.mass[i]*sheet.gravityY,0};
        if(!goals.points.empty())
        {
            const auto& g = goals[i];
            double w = sheet.driveFrequency;
            result.load[i] = result.load[i] + (w*w*g.influence*result.mass[i])*(g.position-x[i]);
        }
    }
    for(const auto& disk : goals.slides)
    {
        auto i = disk.vertex;
        const double w = sheet.driveFrequency;
        result.load.at(i) = result.load.at(i) +
            (w*w*disk.influence*result.mass.at(i))*disk.correction(x.at(i));
    }
    for(auto& part : result.parts)
    {
        if(!(part.mass > 0) || !std::isfinite(part.mass))
            throw std::invalid_argument("Sag-free: invalid component mass");
        for(double& c : part.center) c /= part.mass;
    }
}
}

SupportCheck inspectSupport(const SupportSheet& sheet, const std::vector<SupportBody>& bodies,
                            const DriveField& goals, const Checkpoint& cancel)
{
    using namespace geometry;
    const auto& xyz = sheet.surface.positions;
    validateSurface(xyz,sheet.surface.triangles);
    const int count = static_cast<int>(xyz.size()/3);
    if(!(sheet.radius > 0 && sheet.density > 0) || !std::isfinite(sheet.gravityY)
       || (!goals.points.empty() && goals.size() != xyz.size()/3))
        throw std::invalid_argument("Sag-free: invalid initial loads");
    std::vector<V> x(count);
    for(int i = 0; i < count; ++i) x[i] = point(xyz,i);
    SupportCheck result;
    loadParts(sheet,goals,x,result);
    std::vector<Island> islands(result.parts.size());
    for(int i = 0; i < count; ++i)
    {
        auto id = result.partAt[i];
        auto& part = islands[id];
        part.radius = std::max(part.radius,std::sqrt(squared(x[i]-result.parts[id].center)));
    }
    auto column = [&](int i, int body, const V& n) {
        auto id = result.partAt[i];
        auto& part = islands[id];
        const auto& stats = result.parts[id];
        auto mode = wrench(x[i],stats.center,part.radius,n);
        part.columns.push_back({i,body,n,mode,result.mass[i]/stats.mass});
    };
    for(int i = 0; i < count; ++i)
    {
        auto id = result.partAt[i];
        auto& part = islands[id];
        auto load = wrench(x[i],result.parts[id].center,part.radius,result.load[i]);
        for(int d = 0; d < 6; ++d) part.target[d] -= load[d];
    }
    std::vector<bool> pinned(count);
    for(auto i : sheet.fixed)
    {
        if(pinned.at(i)) throw std::invalid_argument("Sag-free: duplicate pin");
        pinned[i] = true;
        ++result.parts[result.partAt[i]].pins;
        for(int d = 0; d < 3; ++d)
        {
            V axis{};
            axis[d] = 1;
            column(static_cast<int>(i),-1,axis);
        }
    }
    for(int b = 0; b < static_cast<int>(bodies.size()); ++b)
    {
        const auto& body = bodies[b];
        if(!body.supported) continue;
        const double radius = sheet.radius + body.radius;
        const double cutoff = radius + activationDistance;
        SurfaceTree tree(body.surface);
        for(int i = 0; i < count; ++i)
        {
            if(i % 4096 == 0 && cancel) cancel();
            if(pinned[i]) continue;
            auto v = x[i];
            double best = cutoff * cutoff;
            V delta{};
            tree.visitClosest(Box(v),best,[&](std::size_t, const Face& f, double& limit) {
                V d = v - closest(f,v);
                if(squared(d) < limit)
                {
                    limit = squared(d);
                    delta = d;
                }
            });
            if(best >= cutoff*cutoff) continue;
            if(best <= radius*radius)
                throw std::invalid_argument("Sag-free: invalid initial gap at vertex " + std::to_string(i));
            ++result.parts[result.partAt[i]].candidates;
            for(auto& value : delta) value /= std::sqrt(best);
            column(i,b,delta);
        }
    }
    for(std::size_t id = 0; id < islands.size(); ++id)
    {
        const auto& part = islands[id];
        auto& stats = result.parts[id];
        Wrench dual{}, residual = part.target;
        stats.balanced = balance(part,dual,cancel);
        for(const auto& c : part.columns)
        {
            double p = stats.balanced ? c.weight * product(c.mode,dual) : 0;
            if(c.body >= 0)
            {
                p = std::max(0.0,p);
                result.normals.push_back({c.vertex,c.body,c.normal,p});
            }
            else stats.fixedReaction = stats.fixedReaction + p*c.normal;
            for(int i = 0; i < 6; ++i) residual[i] -= p*c.mode[i];
        }
        stats.residual = std::sqrt(product(residual,residual));
    }
    return result;
}

void SupportCheck::requireBalanced() const
{
    for(const auto& part : parts)
        if(!part.balanced)
            throw std::invalid_argument("Sag-free: insufficient support for force and torque near vertex "
                + std::to_string(part.first) + " (" + std::to_string(part.candidates+3*part.pins)
                + " candidate directions). Check the contact gap and fixed vertices.");
}
}
