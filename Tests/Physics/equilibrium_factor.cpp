// CPU tests for the reusable equilibrium projection. No GPU or Maya needed.
#include "equilibrium_factor.h"
#include <Eigen/SparseCholesky>
#include <algorithm>
#include <future>
#include <iostream>
#include <random>
#include <stdexcept>

namespace
{
using namespace pyrrha::physics;
using Sparse = EquilibriumFactor::Sparse;
using Points = std::vector<Eigen::Vector3d>;

void check(bool condition)
{
    if(!condition) throw std::runtime_error("Unexpected equilibrium factor result");
}

template<class F> void reject(F callback)
{
    try { callback(); }
    catch(const std::invalid_argument&) { return; }
    throw std::runtime_error("Invalid equilibrium input accepted");
}

void run(int width, int height, bool separate, bool coincident)
{
    const int count = width*height;
    const int n = count*3;
    Points rest(count);
    std::vector<Eigen::Triplet<double>> entries;
    std::mt19937 engine(17391);
    std::uniform_real_distribution<double> random(-1.,1.);
    // Sum rank-one contributions with dense, partial and zero blocks,
    // short and long edges, disconnected regions and isolated coordinates.
    auto edge = [&](int a, int b) {
        int ids[6] = {3*a,3*a+1,3*a+2,3*b,3*b+1,3*b+2};
        double d[6];
        for(auto& value : d) value = engine()%5 == 0 ? 0.0 : random(engine);
        for(int i = 0; i < 6; ++i)
            for(int j = i; j < 6; ++j)
                if(d[i]*d[j] != 0)
                    entries.emplace_back(ids[i],ids[j],d[i]*d[j]);
    };
    for(int i = 0; i < count; ++i)
    {
        const int x = i%width, y = i/width;
        rest[i] = {double(x), double(y), 0.2*random(engine)};
        if(coincident) rest[i].setZero();
        if(x+1 < width) edge(i,i+1);
        if(y+1 < height && !(separate && y+1 == height/2))
        {
            edge(i,i+width);
            if(x+1 < width) edge(i,i+width+1);
        }
        if(x+2 < width) edge(i,i+2);
    }
    for(int i = 0; i < n; ++i) entries.emplace_back(i,i,0.03);
    Sparse k(n,n);
    k.setFromTriplets(entries.begin(), entries.end());
    EquilibriumFactor factor;
    int progress = 0;
    factor.compute(k,rest,{},[&](FitStage stage,int done,int total) {
        check(stage == FitStage::factorize && total == 100 && done > progress && done <= total);
        progress = done;
    });
    if(n >= 10000) check(progress == 100);
    Eigen::SimplicialLDLT<Sparse,Eigen::Upper> reference(k);
    check(reference.info() == Eigen::Success);
    for(int trial = 0; trial < 5; ++trial)
    {
        Eigen::VectorXd b(n);
        for(auto& point : b) point = trial ? random(engine) : 0.;
        auto x = factor.solve(b);
        check(x.allFinite());
        check((k.selfadjointView<Eigen::Upper>()*x-b).norm() < 1e-11*(1+b.norm()));
        check((x-reference.solve(b)).norm() < 1e-11*(1+x.norm()));
    }
    reject([&] { factor.solve(Eigen::VectorXd::Ones(n+1)); });
    if(n > 10000)
    {
        const Eigen::VectorXd load = Eigen::VectorXd::LinSpaced(n,-1.,1.);
        const auto original = factor.solve(load);
        // Calls must not share the per-front updates or solve workspace.
        auto other = std::async(std::launch::async,[&] { return factor.solve(-load); });
        check(factor.solve(load) == original);
        check(other.get() == -original);

        // Reuse the same factor across the parallel and serial thresholds.
        Sparse tiny(3,3);
        tiny.setIdentity();
        factor.compute(tiny,Points(1,Eigen::Vector3d::Zero()),{},{});
        check(factor.solve(Eigen::Vector3d::Ones()) == Eigen::Vector3d::Ones());
        factor.compute(k,rest,{},{});
        check(factor.solve(load) == original);

        auto indefinite = k;
        indefinite.coeffRef(0,0) = -1.;
        bool failed = false;
        try { factor.compute(indefinite,rest,{},{}); }
        catch(const std::runtime_error&) { failed = true; }
        check(failed);

        struct Stop {};
        bool requested = false;
        try
        {
            factor.compute(k,rest,[&] { if(requested) throw Stop{}; },
                [&](FitStage,int,int) { requested = true; });
            check(false);
        }
        catch(const Stop&) { check(requested); }
        try { factor.solve(Eigen::VectorXd::Zero(n)); }
        catch(const std::logic_error&) { return; }
        throw std::runtime_error("Cancelled factor reused");
    }
}

void errors()
{
    Points p(2,Eigen::Vector3d::Zero());
    EquilibriumFactor f;
    reject([&] { f.compute(Sparse(5,5),p,{},{}); });
    reject([&] { f.compute(Sparse(6,3),p,{},{}); });
    reject([&] { f.compute(Sparse(3,3),p,{},{}); });
    p[0][1] = std::numeric_limits<double>::infinity();
    reject([&] { f.compute(Sparse(6,6),p,{},{}); });
    p[0].setZero();
    Sparse invalid(6,6);
    invalid.setIdentity();
    invalid.coeffRef(1,4) = std::numeric_limits<double>::quiet_NaN();
    reject([&] { f.compute(invalid,p,{},{}); });
    try { f.compute(Sparse(6,6),p,{},{}); }
    catch(const std::runtime_error&) { return; }
    throw std::runtime_error("Singular equilibrium matrix accepted");
}
}

int main()
{
    try
    {
        errors();
        run(1,1,false,false);
        run(8,8,false,false);
        run(1,177,true,false);
        run(9,37,false,true);
        run(67,51,true,false);
        std::cout << "Equilibrium factor and cancellation passed\n";
        return 0;
    }
    catch(const std::exception& e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
