#include "prestress.h"
#include "equilibrium_factor.h"
#include "parallel.h"
#include "support.h"
#include <pyrrha/digest.h>

#include <Eigen/Geometry>
#include <nlohmann/json.hpp>
#include <algorithm>
#include <chrono>
#include <fstream>
#include <numeric>
#include <stdexcept>

namespace pyrrha::physics
{
namespace
{
using Point = Prestress::Point;
using Vector = Prestress::Vector;
using Clock = std::chrono::steady_clock;
using Sparse = Eigen::SparseMatrix<double>;

struct Hinge
{
    Point first, second;
    double alongK, alongL, weight;

    Hinge(const Point& edge, const Point& k, const Point& l)
    {
        const double length2 = edge.squaredNorm(), length = std::sqrt(length2);
        const Point n = edge.cross(k), m = l.cross(edge);
        const double a = n.norm(), b = m.norm();
        if(!(a > 0 && b > 0))
            throw std::runtime_error("Sag-free: collapsed hinge");
        first = n * (length / (a*a));
        second = m * (length / (b*b));
        alongK = edge.dot(k)/length2;
        alongL = edge.dot(l)/length2;
        // d^2 E / d theta^2 = 6 kappa L^2 / (A_left + A_right).
        weight = 12 * length2 / (a+b);
    }

    std::array<Point,4> gradient() const
    {
        Point j = -alongK*first - alongL*second;
        return {-first - second - j, j, first, second};
    }
};

struct Triangle
{
    double area;
    Point a, b;
    std::array<Eigen::Vector2d, 3> basis;

    Triangle(const Point& u, const Point& v)
    {
        double length = u.norm();
        a = u / length;
        double projection = a.dot(v);
        Point altitude = v - projection*a;
        double height = altitude.norm();
        b = altitude / height;
        area = 0.5*length*height;
        basis[1] = {1.0/length, -projection/(length*height)};
        basis[2] = {0, 1.0/height};
        basis[0] = -basis[1]-basis[2];
    }

    // Gradients of the two unit stretches and the shear invariant at F0.
    std::array<Point,3> strain(int i) const
    {
        double r = basis[i].x(), s = basis[i].y();
        return {r*a, s*b, s*a+r*b};
    }
};

class Equation
{
    std::vector<int> index;
    Sparse matrix;
    EquilibriumFactor factor;
    int count = 0;
public:
    template<class Edges>
    Equation(const Sheet& sheet, const Edges& edges) : index(sheet.rest.size()/3, 0)
    {
        for(auto i : sheet.fixed) index.at(i) = -1;
        for(auto& i : index)
            if(i == 0) { i = count; count += 3; }
        if(count == 0) throw std::invalid_argument("Sag-free: no free vertices");
        // Each off-diagonal 3x3 block joins the ends of a mesh edge or
        // the two wings of a hinge. Reserve once, then accumulate directly
        // in place instead of storing every repeated rank-one contribution.
        Eigen::VectorXi capacity = Eigen::VectorXi::Constant(count,3);
        auto block = [&](int a, int b) {
            const int i = index[a], j = index[b];
            if(i >= 0 && j >= 0) capacity.segment<3>(std::max(i,j)).array() += 3;
        };
        for(const auto& e : edges)
        {
            block(e.i,e.j);
            if(e.l >= 0) block(e.k,e.l);
        }
        matrix.resize(count,count);
        matrix.reserve(capacity);
    }

    // Add W B B^T to the upper triangle of the dual normal equations.
    template<std::size_t N>
    void add(const std::array<int,N>& ids, const std::array<Point,N>& g, double w)
    {
        for(std::size_t i = 0; i < N; ++i)
        {
            int row = index[ids[i]];
            if(row < 0) continue;
            for(std::size_t j = 0; j < N; ++j)
            {
                int col = index[ids[j]];
                if(col < row) continue;
                for(int k = 0; k < 3; ++k)
                    for(int l = col == row ? k : 0; l < 3; ++l)
                    {
                        double value = w*g[i][k]*g[j][l];
                        if(value != 0) matrix.coeffRef(row+k,col+l) += value;
                    }
            }
        }
    }

    void prepare(const Vector& position, const Checkpoint& cancel, const FitProgress& progress)
    {
        Sparse k;
        k.swap(matrix);
        // An isolated flat triangle has no transverse linear stiffness.
        // Eigen's writable sparse diagonal needs a slot even in that row.
        for(int i = 0; i < count; ++i) k.coeffRef(i,i) += 0.0;
        k.makeCompressed();
        // Select a finite dual in the nullspace of rigid motions. This
        // term is never applied to the forward simulation or to its mass.
        const double scale = k.diagonal().maxCoeff();
        if(!(scale > 0) || !std::isfinite(scale))
            throw std::invalid_argument("Sag-free: invalid shell stiffness");
        k.diagonal().array() += 1e-14 * scale;
        if(cancel) cancel();
        Vector free;
        free.reserve(count/3);
        for(std::size_t i = 0; i < index.size(); ++i)
            if(index[i] >= 0) free.push_back(position[i]);
        factor.compute(k,free,cancel,progress);
        if(cancel) cancel();
    }

    Vector solve(const Vector& load) const
    {
        Eigen::VectorXd rhs(count);
        for(std::size_t i = 0; i < index.size(); ++i)
            if(index[i] >= 0) rhs.segment<3>(index[i]) = load[i];
        Eigen::VectorXd u = factor.solve(rhs);
        if(!u.allFinite())
            throw std::runtime_error("Sag-free: invalid shell equilibrium solution");
        Vector result(index.size(), Point::Zero());
        for(std::size_t i = 0; i < index.size(); ++i)
            if(index[i] >= 0) result[i] = u.segment<3>(index[i]);
        return result;
    }
};

struct Side
{
    int i, j, k, corner;
};

// Proximal map of a quadratic energy with an extra cost on compressive
// principal stresses. The shear coordinate has twice the metric weight.
Point positivePart(const Point& s)
{
    const double mean = 0.5*(s.x()+s.y()), d = s.x()-mean;
    const double r = std::sqrt(d*d+s.z()*s.z());
    if(mean >= r) return s;
    if(mean <= -r) return Point::Zero();
    return ((mean+r)/(2*r))*Point(r+d, r-d, s.z());
}

struct State
{
    Vector stress;
    std::vector<double> moment, pressure;
    State(std::size_t triangles, std::size_t edges, std::size_t contacts)
        : stress(triangles, Point::Zero()), moment(edges,0), pressure(contacts,0) {}
};

enum class Writes { shared, perElement };

// Assembly scatters into shared rows in input order. Local projections
// write one stress or moment per element and can run independently.
template<class F>
void visitElements(std::size_t count, Writes writes, const Checkpoint& cancel, const F& visit)
{
    constexpr std::size_t batch = 4096;
    auto run = [&](std::size_t first) {
        const auto end = std::min(first+batch,count);
        for(auto i = first; i < end; ++i) visit(i);
    };
    if(writes == Writes::perElement && count >= 8*batch)
    {
        if(cancel) cancel();
        std::vector<std::size_t> starts;
        for(std::size_t i = 0; i < count; i += batch) starts.push_back(i);
        forIndependent(starts,run);
    }
    else
        for(std::size_t i = 0; i < count; i += batch)
        {
            if(cancel) cancel();
            run(i);
        }
}
}

Prestress Prestress::fit(const Sheet& sheet, const std::vector<Body>& bodies, double gravityY,
                         const fs::path& directory, const Checkpoint& cancel,
                         const DriveField& initialGoals, const std::string& inputHash,
                         const FitProgress& progress)
{
    const auto start = Clock::now();
    if(progress) progress(FitStage::support, 0, 0);
    auto loads = supportFor(sheet, bodies, gravityY, cancel, initialGoals);
    Prestress state;
    state.vertices = sheet.rest.size()/3;
    Vector x(state.vertices);
    for(std::size_t i = 0; i < x.size(); ++i)
        x[i] = Eigen::Vector3f(sheet.rest.data()+3*i).cast<double>();
    if(cancel) cancel();
    const auto& faces = sheet.triangles;
    std::vector<int> edgeAt(faces.size());
    std::vector<Side> sides;
    sides.reserve(faces.size());
    for(int t = 0; t < static_cast<int>(faces.size()); t += 3)
        for(int d = 0; d < 3; ++d)
        {
            int i = faces[t+d], j = faces[t+(d+1)%3], k = faces[t+(d+2)%3];
            sides.push_back({std::min(i,j), std::max(i,j), k, t+d});
        }
    std::sort(sides.begin(), sides.end(), [](const Side& a, const Side& b) {
        return std::tie(a.i,a.j,a.k) < std::tie(b.i,b.j,b.k);
    });
    for(const auto& s : sides)
    {
        auto& edges = state.edges;
        if(!edges.empty() && edges.back().i == s.i && edges.back().j == s.j)
            edges.back().l = s.k;
        else
            edges.push_back({s.i,s.j,s.k,-1,0,0});
        edgeAt[s.corner] = static_cast<int>(edges.size()-1);
    }
    sides.clear();
    sides.shrink_to_fit();
    const double stretch = 2 * sheet.stretch * (2*sheet.radius) / (1 - 0.3*0.3);
    const double shear = 2 * sheet.shear / 2.6;
    const double stiffness = std::sqrt(stretch * 2 * shear);
    const Point modulus(stiffness, stiffness, .5*stiffness);
    Equation equation(sheet,state.edges);
    auto triangles = [&](auto&& visit, Writes writes = Writes::shared) {
        visitElements(faces.size()/3,writes,cancel,[&](std::size_t index) {
            int t = int(3*index);
            int i = faces[t], j = faces[t+1], k = faces[t+2];
            const Triangle tri(x[j]-x[i], x[k]-x[i]);
            visit(t, std::array<int,3>{i,j,k}, tri);
        });
    };
    auto hinges = [&](auto&& visit, Writes writes = Writes::shared) {
        visitElements(state.edges.size(),writes,cancel,[&](std::size_t index) {
            auto& e = state.edges[index];
            if(e.l < 0) return;
            const Hinge h(x[e.j]-x[e.i], x[e.k]-x[e.i], x[e.l]-x[e.i]);
            visit(e, std::array<int,4>{e.i,e.j,e.k,e.l}, h);
        });
    };
    triangles([&](int, const auto& ids, const Triangle& tri) {
        auto a = tri.strain(0), b = tri.strain(1), c = tri.strain(2);
        for(int d = 0; d < 3; ++d)
            equation.add(ids, {a[d], b[d], c[d]}, tri.area*modulus[d]);
    });
    hinges([&](Edge&, const auto& ids, const Hinge& h) {
        equation.add(ids, h.gradient(), sheet.bending*h.weight);
    });
    auto contactWeight = [&](int i) { return loads.mass[i] * 25000; };
    for(const auto& c : loads.normals)
        equation.add<1>({c.vertex},{c.normal},contactWeight(c.vertex));
    const auto assembled = Clock::now();
    if(progress) progress(FitStage::factorize, 0, 0);
    equation.prepare(x,cancel,progress);
    const auto factored = Clock::now();
    // Douglas-Rachford splitting in the compliance metric. A single
    // factorization projects to exact force balance. The local pass
    // penalizes compression and forbids tensile contact reactions.
    State value(faces.size()/3,state.edges.size(),loads.normals.size()), scaled = value;
    constexpr int passes = 72;
    constexpr double rho = 4.0, compression = 40.0, relaxation = 1.65;
    auto shift = [&](double projected, double previous) {
        return (2*projected-previous)*rho/(1+rho);
    };
    auto edgeIndex = [&](const Edge& e) { return &e-state.edges.data(); };
    for(int iteration = 0; iteration < passes; ++iteration)
    {
        if(cancel) cancel();
        if(progress && iteration%4 == 0) progress(FitStage::project, iteration, passes);
        Vector rhs = loads.load;
        triangles([&](int t, const auto& ids, const Triangle& tri) {
            const auto& s = scaled.stress[t/3];
            for(int d = 0; d < 3; ++d)
            {
                const auto g = tri.strain(d);
                for(int a = 0; a < 3; ++a) rhs[ids[d]] -= tri.area*s[a]*g[a];
            }
        });
        hinges([&](Edge& e, const auto& ids, const Hinge& h) {
            auto g = h.gradient();
            for(int d = 0; d < 4; ++d) rhs[ids[d]] -= scaled.moment[edgeIndex(e)]*g[d];
        });
        for(std::size_t a = 0; a < loads.normals.size(); ++a)
        {
            const auto& c = loads.normals[a];
            rhs[c.vertex] += scaled.pressure[a]*c.normal;
        }
        const Vector u = equation.solve(rhs);
        triangles([&](int t, const auto& ids, const Triangle& tri) {
            Point strain = Point::Zero();
            for(int d = 0; d < 3; ++d)
            {
                auto g = tri.strain(d);
                for(int a = 0; a < 3; ++a) strain[a] += g[a].dot(u[ids[d]]);
            }
            auto& old = scaled.stress[t/3];
            auto& s = value.stress[t/3];
            s = old + modulus.cwiseProduct(strain);
            Point prox = (2*s-old)*(rho/(1+rho));
            prox += (compression/(1+rho+compression))*(positivePart(prox)-prox);
            old += relaxation*(prox-s);
        },Writes::perElement);
        hinges([&](Edge& e, const auto& ids, const Hinge& h) {
            const auto g = h.gradient();
            double turn = 0;
            for(int d = 0; d < 4; ++d) turn += g[d].dot(u[ids[d]]);
            auto& old = scaled.moment[edgeIndex(e)];
            auto& m = value.moment[edgeIndex(e)];
            m = old + sheet.bending*h.weight*turn;
            old += relaxation*(shift(m,old)-m);
        },Writes::perElement);
        for(std::size_t a = 0; a < loads.normals.size(); ++a)
        {
            const auto& c = loads.normals[a];
            auto& old = scaled.pressure[a];
            auto& p = value.pressure[a];
            p = old - contactWeight(c.vertex)*c.normal.dot(u[c.vertex]);
            old += relaxation*(std::max(0.0,shift(p,old))-p);
        }
    }
    double worstPressure = 0;
    for(std::size_t a = 0; a < loads.normals.size(); ++a)
    {
        const auto& c = loads.normals[a];
        double p = value.pressure[a];
        worstPressure = std::min(p,worstPressure);
        if(p<=0) continue;
        ++loads.contacts;
        loads.load[c.vertex] += p*c.normal;
        loads.reactions[c.body] += p*c.normal;
    }
    const auto solved = Clock::now();
    double maxStress = 0, maxTurn = 0;
    int worstFace = -1, worstEdge = -1;
    // Express 1/2 A S:(F^T F - I) as three signed squared-edge terms.
    // This stores the symmetric material stress, independent of world axes.
    triangles([&](int t, const auto&, const Triangle& tri) {
        const auto& s = value.stress[t/3];
        if(s.norm() > maxStress) { maxStress = s.norm(); worstFace = t/3; }
        Eigen::Matrix2d stress;
        stress << s.x(), s.z(), s.z(), s.y();
        for(int d = 0; d < 3; ++d)
            state.edges[edgeAt[t+d]].stress -=
                tri.area * tri.basis[d].dot(stress*tri.basis[(d+1)%3]);
    });
    hinges([&](Edge& e, const auto&, const Hinge& h) {
        const double turn = value.moment[edgeIndex(e)]/(sheet.bending*h.weight);
        if(std::abs(turn) > maxTurn)
        {
            maxTurn = std::abs(turn);
            worstEdge = static_cast<int>(&e - state.edges.data());
        }
        e.moment = sheet.bending*h.weight*turn;
    });
    Vector f(x.size());
    state.forces(x, f);
    std::vector<bool> pinned(x.size());
    for(auto i : sheet.fixed) pinned[i] = true;
    double error = 0, weight = 0, worst = 0;
    int worstVertex = -1;
    Point pins = Point::Zero();
    for(std::size_t i = 0; i < f.size(); ++i)
    {
        Point residual = f[i]+loads.load[i];
        if(pinned[i]) { pins -= residual; continue; }
        double acceleration = residual.norm()/loads.mass[i];
        if(acceleration > worst)
        {
            worst = acceleration;
            worstVertex = static_cast<int>(i);
        }
        error += residual.squaredNorm()/loads.mass[i];
        weight += loads.mass[i];
    }
    const double rms = std::sqrt(error/weight);
    const auto seconds = [](auto duration) { return std::chrono::duration<double>(duration).count(); };
    nlohmann::json reactions = nlohmann::json::array();
    for(const Point& p : loads.reactions) reactions.push_back({p.x(),p.y(),p.z()});
    nlohmann::json report = {
        {"schema",1}, {"method","intrinsic-stress-v1"}, {"vertices",x.size()},
        {"inputHash",inputHash}, {"topologyHash",topologyHash(static_cast<unsigned>(x.size()),faces)},
        {"triangles",faces.size()/3}, {"edges",state.edges.size()}, {"components",loads.components},
        {"mass_kg",std::accumulate(loads.mass.begin(),loads.mass.end(),0.0)},
        {"gravity_y_m_s2",gravityY}, {"fixed_vertices",sheet.fixed.size()},
        {"candidate_normals",loads.candidates}, {"support_normals",loads.contacts},
        {"estimated_body_reactions_N",reactions}, {"fixed_reaction_N",{pins.x(),pins.y(),pins.z()}},
        {"balance_residual_N",loads.residual}, {"rms_residual_m_s2",rms},
        {"minimum_trial_pressure_N",worstPressure},
        {"max_residual_m_s2",worst}, {"worst_vertex",worstVertex},
        {"max_stress_N_m",maxStress}, {"worst_face",worstFace},
        {"max_rest_angle_shift_rad",maxTurn}, {"worst_edge",worstEdge},
        {"assembly_s",seconds(assembled-start)}, {"solve_s",seconds(solved-assembled)},
        {"factorization","multifrontal-llt"}, {"factor_s",seconds(factored-assembled)},
        {"fit_s",seconds(Clock::now()-start)}};
    auto saveReport = [&] {
        std::ofstream json(directory / "sag-free.json");
        json.exceptions(std::ios::badbit | std::ios::failbit);
        json << report.dump(2) << '\n';
        json.close();
    };
    if(!std::isfinite(rms) || rms > 1e-3*std::max(1.0,std::abs(gravityY)))
    {
        saveReport();
        throw std::runtime_error("Sag-free: unresolved force near vertex " + std::to_string(worstVertex));
    }
    if(!std::isfinite(maxTurn) || maxTurn >= 3.141592653589793)
    {
        saveReport();
        throw std::runtime_error("Sag-free: unachievable hinge moment at edge " + std::to_string(worstEdge));
    }
    Digest checksum;
    std::ofstream binary(directory / "sag-free.bin", std::ios::binary);
    binary.exceptions(std::ios::badbit | std::ios::failbit);
    for(const auto& e : state.edges)
    {
        const std::int32_t id[] = {e.i,e.j,e.k,e.l};
        const double value[] = {e.stress,e.moment};
        binary.write(reinterpret_cast<const char*>(id), sizeof(id));
        binary.write(reinterpret_cast<const char*>(value), sizeof(value));
        checksum.update(id,sizeof(id));
        checksum.update(value,sizeof(value));
    }
    binary.close();
    report["stateHash"] = checksum.finish();
    saveReport();
    if(progress) progress(FitStage::complete, passes, passes);
    return state;
}

std::vector<Prestress::Quadratic> Prestress::takeConvexTerms()
{
    std::vector<Quadratic> result;
    for(auto& edge : edges)
        if(edge.stress > 0)
        {
            result.push_back({edge.i,edge.j,edge.stress});
            edge.stress = 0.;
        }
    return result;
}

void Prestress::groupForces(std::vector<int> owner)
{
    if(owner.size() != vertices || owner.empty()
       || std::any_of(owner.begin(),owner.end(),[&](int id) { return id < 0 || id >= int(vertices); }))
        throw std::invalid_argument("Sag-free: invalid force group");
    std::vector<ForceGroup> tasks(*std::max_element(owner.begin(),owner.end())+1);
    for(int i = 0; i < int(tasks.size()); ++i) tasks[i].id = i;
    // Only edges crossing a group boundary need a second evaluation.
    // Store indices so transferring convex terms cannot stale the plan.
    for(std::size_t index = 0; index < edges.size(); ++index)
    {
        const auto& e = edges[index];
        const int i = owner[e.i], j = owner[e.j];
        tasks[i].edges.push_back(index);
        if(j != i) tasks[j].edges.push_back(index);
        if(e.l < 0) continue;
        const int k = owner[e.k], l = owner[e.l];
        if(k != i && k != j) tasks[k].edges.push_back(index);
        if(l != i && l != j && l != k) tasks[l].edges.push_back(index);
    }
    writer = std::move(owner);
    groups = std::move(tasks);
}

void Prestress::forces(std::span<const Point> x, std::span<Point> force) const
{
    if(x.size() != vertices || force.size() != vertices)
        throw std::invalid_argument("Sag-free: changing surface size");
    std::fill(force.begin(), force.end(), Point::Zero());
    auto accumulate = [&](const Edge& e, const auto& owns) {
        const Point edge = x[e.j]-x[e.i];
        Point df = e.stress * edge;
        if(e.l >= 0)
        {
            const Hinge h(edge, x[e.k]-x[e.i], x[e.l]-x[e.i]);
            Point k = e.moment*h.first, l = e.moment*h.second;
            df -= h.alongK*k + h.alongL*l;
            if(owns(e.i)) force[e.i] += k+l;
            if(owns(e.k)) force[e.k] -= k;
            if(owns(e.l)) force[e.l] -= l;
        }
        if(owns(e.i)) force[e.i] += df;
        if(owns(e.j)) force[e.j] -= df;
    };
    if(groups.empty())
    {
        for(const auto& e : edges) accumulate(e,[](int) { return true; });
        return;
    }
    forIndependent(groups,[&](const ForceGroup& group) {
        auto owns = [&](int v) { return writer[v] == group.id; };
        for(auto index : group.edges) accumulate(edges[index],owns);
    });
}

double Prestress::energy(std::span<const Point> x) const
{
    if(x.size() != vertices)
        throw std::invalid_argument("Sag-free: changing surface size");
    double value = 0;
    for(const auto& e : edges)
    {
        const Point edge = x[e.j]-x[e.i];
        value += 0.5 * e.stress * edge.squaredNorm();
        if(e.l < 0) continue;
        const Point n = edge.cross(x[e.k]-x[e.i]), m = (x[e.l]-x[e.i]).cross(edge);
        value += e.moment * std::atan2(edge.normalized().dot(m.cross(n)), n.dot(m));
    }
    return value;
}
}
