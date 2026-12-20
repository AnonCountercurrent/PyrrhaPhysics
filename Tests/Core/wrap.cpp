#include <pyrrha/wrap_codec.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <numeric>
#include <random>
#include <stdexcept>

using namespace pyrrha;

namespace
{
void expect(bool ok, const char* why)
{
    if(!ok) throw std::runtime_error(why);
}

template<class F>
void rejects(F operation, const char* needle = "")
{
    try { operation(); }
    catch(const std::invalid_argument& e)
    {
        if(std::string(e.what()).find(needle) != std::string::npos) return;
        throw;
    }
    throw std::runtime_error("Bad wrap data accepted");
}

WrapBinding accepted(WrapReport report)
{
    expect(report.issues.empty() && report.binding.has_value(), "Binding should succeed");
    return std::move(*report.binding);
}

void close(const Positions& a, const Positions& b)
{
    expect(trackingError(a,b).distance < 3e-7, "Unexpected transported point");
}

Positions transform(Positions xyz, double angle)
{
    auto s = std::sin(angle), c = std::cos(angle);
    for(std::size_t j = 0; j < xyz.size(); j += 3)
    {
        double x = xyz[j], z = xyz[j+2];
        xyz[j] = float(c*x-s*z+0.125);
        xyz[j+1] += 0.25f;
        xyz[j+2] = float(s*x+c*z-0.5);
    }
    return xyz;
}

const Positions square{0,0,0, 1,0,0, 1,1,0, 0,1,0};
const Indices plane{0,1,2, 0,2,3}, quad{4}, corners{0,1,2,3};

void frames()
{
    Positions target{-0.01f,0,0.01f, 1.01f,0,0.01f, 0.75f,0.5f,-0.02f, 0.5f,0.5f,0};
    auto binding = accepted(bindWrap({square, plane}, {target, quad, corners}));
    expect(binding.points[3].support.face == 0 && binding.points[3].gap == -1, "Shared edge tie");
    expect(binding.points[0].support.barycentric[0] == 1, "Tangential offset");
    for(double angle : {3.141592653589793, 0.0, -2.35, 1.5707963267948966, 0.0})
    {
        auto driven = evaluateWrap(binding, {transform(square,angle), plane}, {square, quad, corners});
        close(driven,transform(target,angle));
        auto mixed = evaluateWrap(binding, {transform(square,angle), plane}, {square, quad, corners},
                                  {0,0.25,0.5,1},0.5);
        auto expected = square;
        for(std::size_t i = 0; i < square.size(); ++i)
        {
            auto w = std::array<double,4>{0,0.125,0.25,0.5}[i/3];
            expected[i] = float(w*driven[i] + (1-w)*square[i]);
        }
        close(mixed, expected);
    }
    auto scaled = square;
    for(auto& x : scaled) x *= 2;
    auto result = evaluateWrap(binding, {scaled, plane}, {square, quad, corners});
    close(result, {-0.01f,0,0.01f, 2.01f,0,0.01f, 1.5f,1,-0.02f, 1,1,0});
    // Opposite sides of a sharp crease have independent supports. Duplicated
    // seam points are retained even when the two faces are back-to-back.
    Indices faces{3,3}, sides{0,1,2,3,4,5};
    Positions seam{0,0,0, 1,0,0, 1,1,0, 0,0,0, 1,1,0, 0,1,0};
    auto fold = accepted(bindWrap({square, plane}, {seam, faces, sides}));
    auto folded = square;
    folded[9]=1;
    folded[10]=0;
    auto output = evaluateWrap(fold, {folded,plane}, {seam,faces,sides});
    seam[15]=1;
    seam[16]=0;
    close(output,seam);
}

void layers()
{
    Positions layers = square, mid = square;
    for(std::size_t i = 0; i < square.size(); ++i)
    {
        if(i%3 == 2) mid[i] += 0.001f;
        layers.push_back(2*mid[i]-square[i]);
    }
    Indices both{0,1,2,0,2,3,4,6,5,4,7,6};
    auto bind = [&](const WrapOptions& opts) { return bindWrap({layers,both},{mid,quad,corners},opts); };
    auto fails = [&](const WrapOptions& opts, WrapFailure failure) {
        auto report = bind(opts);
        expect(!report.binding && report.issues.size() == 4, "Partial or silent binding");
        for(auto& issue : report.issues)
        {
            expect(issue.reason == failure, "Wrong rejection reason");
            if(failure == WrapFailure::ambiguous)
                expect(issue.competitor && issue.face && issue.gap == 0, "Missing layer witness");
        }
    };
    fails({}, WrapFailure::ambiguous);
    WrapOptions opt;
    opt.side = WrapSide::aligned;
    auto front = accepted(bind(opt));
    opt.side = WrapSide::opposed;
    auto back = accepted(bind(opt));
    expect(front.points[0].gap == -1 && back.points[0].support.face == 2, "Direction filter");
    opt.sourceRegions = {1,1,2,2};
    opt.targetRegions = {1,1,1,1};
    fails(opt, WrapFailure::noDirection);
    opt.side = WrapSide::either;
    opt.targetRegions = {3,3,3,3};
    fails(opt, WrapFailure::noRegion);
    opt.targetRegions = {2,2,2,2};
    opt.maxDistance = 0.0009;
    fails(opt, WrapFailure::tooFar);
    opt.maxDistance = 0.01;
    auto selected = accepted(bind(opt));
    opt.targetRegions[0] = 9;
    auto partial = bind(opt);
    expect(!partial.binding && partial.issues.size() == 1 && partial.issues[0].vertex == 0,
           "Mixed valid and invalid bindings");
    // The selected layer moves far away while the competing one stays put.
    auto expected = mid;
    for(int j = 2; j < 12; j += 3) { layers[12+j] += 1; expected[j] += 1; }
    close(evaluateWrap(front, {layers,both}, {square,quad,corners}),mid);
    close(evaluateWrap(back, {layers,both}, {square,quad,corners}),expected);
    close(evaluateWrap(selected, {layers,both}, {square,quad,corners}),expected);
    auto after = accepted(bind({}));
    expect(after.points[0].gap > 0.99, "Missing competitor distance");
}

void hole()
{
    Positions flat;
    Indices faces;
    for(std::uint32_t y = 0; y < 4; ++y)
        for(std::uint32_t x = 0; x < 4; ++x)
        {
            flat.insert(flat.end(),{float(x),float(y),0});
            if(x == 3 || y == 3 || (x == 1 && y == 1)) continue;
            auto a = 4*y+x;
            faces.insert(faces.end(),{a,a+1,a+5, a,a+5,a+4});
        }
    Positions triangle{1.5f,1.5f,0, 1,1,0, 1.5f,1,0};
    auto result = bindWrap({flat,faces},{triangle,{3},{0,1,2}});
    expect(!result.binding && result.issues.size() == 1 &&
           result.issues.front().reason == WrapFailure::tooFar &&
           result.issues.front().distance == 0.5, "Hole was filled");
}

void malformed()
{
    PolygonView target{square,quad,corners};
    SurfaceView source{square,plane};
    auto clean = accepted(bindWrap(source,target));
    auto data = packWrap(clean);
    auto unpack = [&] { return unpackWrap(data, clean.sourceTopology, clean.targetTopology); };
    expect(packWrap(unpack()).words == data.words, "Wrap codec changed numeric values");
    rejects([&] { unpackWrap(data, clean.targetTopology, clean.sourceTopology); });
    data.words[3] ^= 1;
    rejects(unpack);
    data = packWrap(clean);
    data.words.pop_back();
    rejects(unpack);
    auto invalid = square;
    invalid[2] = std::numeric_limits<float>::infinity();
    rejects([&] { bindWrap({invalid,plane},target); });
    rejects([&] { bindWrap(source,{invalid,quad,corners}); });
    rejects([&] { bindWrap(source,{square,{3},corners}); });
    rejects([&] { bindWrap(source,{square,quad,{0,1,2,2}}); });
    rejects([&] { bindWrap(source,{square,{3},{0,1,2}}); });
    rejects([&] { bindWrap(source,{square,{5},corners}); });
    rejects([&] { bindWrap(source,{square,quad,{0,1,2,4}}); });
    rejects([&] { evaluateWrap(clean,{square,{0,1,3,1,2,3}},target); },"source topology");
    rejects([&] { evaluateWrap(clean,source,{square,quad,{3,0,1,2}}); },"target topology");
    rejects([&] { evaluateWrap(clean,source,{square,{3,3},plane}); },"target topology");
    rejects([&] { evaluateWrap(clean,source,target,{-1,0,0,0}); });
    rejects([&] { evaluateWrap(clean,source,target,{0}); });
    rejects([&] { evaluateWrap(clean,source,target,{},1.1); });
    auto collapsed = square;
    collapsed[6] = collapsed[7] = 0;
    rejects([&] { evaluateWrap(clean,{collapsed,plane},target); },"triangle 0 at target vertex 0");
    auto bad = [&](auto change) {
        auto data = clean;
        change(data.points.back());
        rejects([&] { evaluateWrap(data,source,target); });
    };
    bad([](auto& b) { b.support.barycentric = {1,0,1}; });
    bad([](auto& b) { b.support.barycentric = {-0.5,0.5,1}; });
    bad([](auto& b) { b.support.face = 2; });
    bad([](auto& b) { b.edge = 3; });
    bad([](auto& b) { b.offset[0] = std::numeric_limits<double>::quiet_NaN(); });
    bad([](auto& b) { b.distance = 0.01; });
    bad([](auto& b) { b.gap = -2; });
    WrapOptions opt;
    opt.known = {{1,{1,0,0}}, {0,{0,1,0}}, {1,{0,1,0}}, {1,{0,0,1}}};
    auto prescribed = accepted(bindWrap(source,target,opt));
    expect(prescribed.points[0].support.face == 1, "Explicit correspondence discarded");
    opt.known[0].face = 9;
    rejects([&] { bindWrap(source,target,opt); });
    opt.known.pop_back();
    rejects([&] { bindWrap(source,target,opt); });
    opt.known.clear();
    opt.sourceRegions = {1,2};
    rejects([&] { bindWrap(source,target,opt); });
}

void exhaustive()
{
    std::mt19937 generator(98123);
    std::uniform_real_distribution<float> value(-1,1);
    Positions random(72*9), targets(48*9);
    for(auto& x : random) x = value(generator);
    for(auto& x : targets) x = value(generator);
    Indices triangles(random.size()/3), indices(targets.size()/3), counts(targets.size()/9,3);
    std::iota(triangles.begin(),triangles.end(),0u);
    std::iota(indices.begin(),indices.end(),0u);
    WrapOptions opt;
    opt.maxDistance = 5;
    opt.ambiguity = 0;
    auto binding = accepted(bindWrap({random,triangles},{targets,counts,indices},opt));
    for(auto i : indices)
    {
        std::vector<std::pair<double, std::uint32_t>> distances;
        for(std::uint32_t f = 0; f < triangles.size()/3; ++f)
        {
            auto a = 3*f;
            auto d = pinDistance(targets,{i},{random,{a,a+1,a+2}});
            distances.emplace_back(d.distance, f);
        }
        std::sort(distances.begin(),distances.end());
        const auto& p = binding.points.at(i);
        expect(p.support.face == distances[0].second &&
               std::abs(p.distance - distances[0].first) < 1e-10 &&
               std::abs(p.distance+p.gap - distances[1].first) < 1e-10, "BVH missed candidate");
    }
    close(evaluateWrap(binding,{random,triangles},{targets,counts,indices}),targets);
}
}

int main()
try
{
    frames();
    layers();
    hole();
    malformed();
    exhaustive();
    std::cout << "Wrap transport, layers, limits, integrity and exhaustive queries passed\n";
    return 0;
}
catch(const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
