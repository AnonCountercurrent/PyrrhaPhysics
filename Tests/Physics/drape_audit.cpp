// Independent discrete check of recorded world-space triangles. Adjacent
// faces sharing a vertex are excluded. This does not assert continuous CCD.
#include "surface_tree.h"
#include <pyrrha/clearance.h>
#include <atomic>
#include <cmath>
#include <fstream>
#include <future>
#include <iomanip>
#include <iostream>
#include <limits>

using namespace pyrrha;
using namespace pyrrha::geometry;

namespace
{
std::size_t countArg(const wchar_t* value, std::size_t limit)
{
    std::size_t end = 0;
    const auto n = std::stoull(value,&end);
    if(value[end] || !n || n > limit)
        throw std::invalid_argument("Invalid count");
    return static_cast<std::size_t>(n);
}

double distanceArg(const wchar_t* value)
{
    std::size_t end = 0;
    const double d = std::stod(value,&end);
    if(value[end] || !std::isfinite(d) || d < 0)
        throw std::invalid_argument("Invalid distance");
    return d;
}

template<class T>
std::vector<T> readArray(const fs::path& path)
{
    const auto size = fs::file_size(path);
    if(!size || size % (sizeof(T)*3)) throw std::invalid_argument("Incomplete triangle or point array");
    std::vector<T> out(size/sizeof(T));
    std::ifstream f(path,std::ios::binary);
    f.exceptions(std::ios::badbit | std::ios::failbit);
    f.read(reinterpret_cast<char*>(out.data()),size);
    return out;
}

IndexedSurface readShape(fs::path path)
{
    const auto xyz = readArray<float>(path.replace_extension(".xyz"));
    const auto triangles = readArray<std::uint32_t>(path.replace_extension(".tri"));
    return IndexedSurface(SurfaceView{xyz,triangles});
}

int band(int argc, wchar_t** argv)
{
    if(argc != 5) throw std::invalid_argument("Usage: PyrrhaDrapeAudit --self-band mesh thickness_m activation_m");
    auto s = readShape(argv[2]).selfClearance(distanceArg(argv[3]),distanceArg(argv[4]));
    std::cout << "range_m,pairs,conflicts,min_within_range_m,face_a,face_b\n"
              << std::setprecision(12) << s.range << ',' << s.pairs << ',' << s.conflicts << ',';
    if(s.pairs)
        std::cout << s.closest.distance << ',' << s.closest.firstFace << ',' << s.closest.secondFace;
    else std::cout << ",,";
    std::cout << '\n';
    return s.conflicts ? 2 : 0;
}

int pairs(int argc, wchar_t** argv)
{
    if(argc < 4) throw std::invalid_argument("Usage: PyrrhaDrapeAudit --pair first second [...]");
    auto source = readShape(argv[2]);
    std::cout << "surface,distance_m,source_face,other_face\n" << std::setprecision(12);
    int code = 0;
    for(int i=3; i < argc; ++i)
    {
        auto hit = source.distanceTo(readShape(argv[i]));
        std::cout << fs::path(argv[i]).stem().string() << ',' << hit.distance << ','
                  << hit.firstFace << ',' << hit.secondFace << '\n';
        if(hit.distance <= 1e-9) code = 2;
    }
    return code;
}

// Unsigned point samples for a colour overlay. The minimum over vertices
// can miss edge contacts, so keep the full triangle check above separate.
int samples(int argc, wchar_t** argv)
{
    if(argc != 4) throw std::invalid_argument("Usage: PyrrhaDrapeAudit --vertices points surface");
    const auto points = readArray<float>(fs::path(argv[2]).replace_extension(".xyz"));
    const auto xyz = readArray<float>(fs::path(argv[3]).replace_extension(".xyz"));
    const auto triangles = readArray<std::uint32_t>(fs::path(argv[3]).replace_extension(".tri"));
    SurfaceTree tree({xyz,triangles});
    std::cout << "vertex,distance_m,face\n" << std::setprecision(17);
    for(std::size_t i = 0; i < points.size()/3; ++i)
    {
        const V p = point(points,i);
        double best = std::numeric_limits<double>::infinity();
        std::size_t id = 0;
        tree.query(p,Box(p),best,id);
        std::cout << i << ',' << std::sqrt(best) << ',' << id << '\n';
    }
    return 0;
}

bool adjacent(const Indices& t, std::size_t i, std::size_t j)
{
    for(int a = 0; a < 3; ++a)
        for(int b = 0; b < 3; ++b)
            if(t[3*i+a] == t[3*j+b]) return true;
    return false;
}

Clearance closest(const SurfaceTree& tree, const Indices& t, double limit)
{
    Clearance answer;
    double best2 = limit * limit;
    for(std::size_t i = 0; i < tree.faceCount() && best2 > 0; ++i)
    {
        const auto& face = tree.face(i);
        tree.visitClosest(Box(face), best2, [&](std::size_t j, const Face& other, double& bound) {
            if(j <= i || adjacent(t, i, j)) return;
            double d2 = distance2(face, other);
            if(d2 <= bound)
            {
                answer = {std::sqrt(d2), i, j};
                bound = d2;
            }
        });
    }
    return answer;
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if(argc > 1 && std::wstring(argv[1]) == L"--self-band") return band(argc,argv);
        if(argc > 1 && std::wstring(argv[1]) == L"--pair") return pairs(argc,argv);
        if(argc > 1 && std::wstring(argv[1]) == L"--vertices") return samples(argc,argv);
        if(argc < 5 || argc > 6)
            throw std::runtime_error("Usage: PyrrhaDrapeAudit triangles.u32 frames.xyz vertexCount threads [range_m]");
        const auto bytes = fs::file_size(argv[1]);
        const auto frames = fs::file_size(argv[2]);
        const auto size = countArg(argv[3],std::numeric_limits<std::size_t>::max()/sizeof(float)/3)*3;
        const auto count = countArg(argv[4],32);
        const double range = argc == 6 ? distanceArg(argv[5]) : 1e-9;
        const auto buffer = size*sizeof(float);
        if(!bytes || bytes%12 || !frames || frames%buffer || !(range > 0))
            throw std::runtime_error("Invalid frame or buffer size");
        Indices indices(bytes/sizeof(std::uint32_t));
        std::ifstream triangles(fs::path(argv[1]),std::ios::binary);
        triangles.exceptions(std::ios::badbit|std::ios::failbit);
        triangles.read(reinterpret_cast<char*>(indices.data()),bytes);
        std::vector<Clearance> results(frames/buffer);
        std::atomic<std::size_t> next = 0;
        auto check = [&] {
            std::ifstream stream(fs::path(argv[2]),std::ios::binary);
            stream.exceptions(std::ios::badbit|std::ios::failbit);
            Positions points(size);
            std::optional<SurfaceTree> tree;
            for(auto i = next++; i < results.size(); i = next++)
            {
                stream.seekg(i*buffer);
                stream.read(reinterpret_cast<char*>(points.data()), buffer);
                const SurfaceView sample{points, indices};
                if(!tree) tree.emplace(sample);
                else tree->refit(sample);
                results[i] = closest(*tree, indices, i ? range : std::numeric_limits<double>::infinity());
            }
        };
        std::vector<std::future<void>> jobs;
        for(std::size_t i = 0; i < std::min(count,results.size()); ++i)
            jobs.push_back(std::async(std::launch::async,check));
        for(auto& job : jobs) job.get();
        std::cout << "sample,range_m,distance_if_within_range_m,face_a,face_b\n" << std::setprecision(12);
        int code = 0;
        for(std::size_t i = 0; i < results.size(); ++i)
        {
            const auto& result = results[i];
            std::cout << i << ',' << (i ? range : std::numeric_limits<double>::infinity()) << ',';
            if(std::isfinite(result.distance))
                std::cout << result.distance << ',' << result.firstFace << ',' << result.secondFace;
            else std::cout << ",,";
            std::cout << '\n';
            if(result.distance <= 1e-9) code = 2;
        }
        return code;
    }
    catch(const std::exception& e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
