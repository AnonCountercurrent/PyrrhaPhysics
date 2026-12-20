// Inspect fixed-topology streams of original garment and mannequin samples.
// Distances are unsigned. The self metric excludes triangles with a shared vertex.
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include "mesh_io.h"
#include "surface_tree.h"

#include <atomic>
#include <chrono>
#include <future>
#include <mutex>
#include <sstream>
#include <iomanip>
#include <iostream>

namespace
{
using namespace pyrrha;
using namespace pyrrha::geometry;
using fixture::read;
using fixture::readVector;

struct Mesh
{
    std::size_t vertices;
    Indices triangles;
    Positions xyz;
    std::optional<SurfaceTree> tree;

    explicit Mesh(std::istream& input)
    {
        vertices = read<std::uint32_t>(input);
        auto count = read<std::uint32_t>(input);
        if(!vertices || vertices > 2000000 || !count || count > 5000000)
            throw std::runtime_error("Bad triangle or vertex count");
        triangles = readVector<std::uint32_t>(input, 3*count);
    }

    void frame(std::istream& input)
    {
        xyz = readVector<float>(input, 3*vertices);
        SurfaceView mesh{xyz,triangles};
        if(tree) tree->refit(mesh);
        else tree.emplace(mesh);
    }

    std::vector<float> distances(const Mesh& other) const
    {
        std::vector<float> distances(vertices);
        for(std::size_t i = 0; i < vertices; ++i)
        {
            V p = point(xyz,i);
            double best = std::numeric_limits<double>::infinity();
            std::size_t face = 0;
            other.tree->query(p,Box(p),best,face);
            distances[i] = static_cast<float>(std::sqrt(best));
        }
        return distances;
    }

    bool share(std::size_t a, std::size_t b) const
    {
        for(int i = 0; i < 3; ++i)
            for(int j = 0; j < 3; ++j)
                if(triangles[3*a+i] == triangles[3*b+j]) return true;
        return false;
    }

    Clearance self() const
    {
        Clearance result;
        double best = std::numeric_limits<double>::infinity();
        auto count = triangles.size()/3;
        for(std::size_t i = 0; i < count && best > 0; ++i)
        {
            Face f({xyz,triangles},i);
            tree->visitClosest(Box(f),best,[&](std::size_t j,const Face& g,double& bound) {
                if(j <= i || share(i,j)) return;
                const double d = distance2(f,g);
                if(d < bound)
                {
                    bound = d;
                    result.firstFace = i;
                    result.secondFace = j;
                }
            });
        }
        result.distance = std::sqrt(best);
        return result;
    }
};

void print(std::ostream& out, const Clearance& value)
{
    out << ',' << 1000*value.distance << ',' << value.firstFace << ',' << value.secondFace;
}

// Unique outputs and disjoint, indexed point blocks. The CSV is emitted only
// after all workers finish, in sample order, so thread scheduling is invisible.
class SampleOutput
{
    HANDLE handle;
    std::mutex mutex;
public:
    explicit SampleOutput(const fs::path& path)
        : handle(CreateFileW(path.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr,
                             CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr))
    {
        if(handle == INVALID_HANDLE_VALUE) throw std::runtime_error("Use a fresh writable output file");
    }
    ~SampleOutput() { CloseHandle(handle); }
    SampleOutput(const SampleOutput&) = delete;
    SampleOutput& operator=(const SampleOutput&) = delete;

    void write(std::uint64_t offset, const void* bytes, std::size_t size)
    {
        std::lock_guard<std::mutex> guard(mutex);
        LARGE_INTEGER position;
        position.QuadPart = static_cast<LONGLONG>(offset);
        DWORD written = 0;
        if(size > MAXDWORD || !SetFilePointerEx(handle,position,nullptr,FILE_BEGIN)
           || !WriteFile(handle,bytes,static_cast<DWORD>(size),&written,nullptr) || written != size)
            throw std::runtime_error("Cannot write distance results");
    }
};

struct PairStream
{
    std::ifstream input;
    std::uint32_t count;
    Mesh cloth, body;
    std::streamoff offset, stride;

    explicit PairStream(const fs::path& path)
        : input(path,std::ios::binary), count(header(input)), cloth(input), body(input),
          offset(input.tellg()), stride(3*(cloth.vertices+body.vertices)*sizeof(float))
    {
        if(offset < 0 || fs::file_size(path) != offset+count*stride)
            throw std::runtime_error("Unexpected sample stream size");
    }

    static std::uint32_t header(std::istream& file)
    {
        if(read<std::uint32_t>(file) != 1) throw std::runtime_error("Unsupported data");
        auto n = read<std::uint32_t>(file);
        if(!n || n > 1000000) throw std::runtime_error("Invalid number of samples");
        return n;
    }

    void frame(std::size_t k)
    {
        input.seekg(offset+static_cast<std::streamoff>(k)*stride);
        cloth.frame(input);
        body.frame(input);
    }

    std::array<Clearance,3> measure(std::size_t k, SampleOutput* points)
    {
        if(k != 0) frame(k);
        if(points)
        {
            auto d = cloth.distances(body);
            const auto length = d.size()*sizeof(float);
            points->write(k*length,d.data(),length);
        }
        return {cloth.self(),body.self(),cloth.tree->distanceTo(*body.tree)};
    }
};
}

int wmain(int argc, wchar_t** argv)
try
{
    if(argc < 3 || argc > 5)
        throw std::invalid_argument("DrapeProbe samples.bin report.csv [distances.f32 [threads]]");
    unsigned threads = 1;
    if(argc==5)
    {
        std::wstring choice = argv[4];
        if(choice.size()!=1 || choice[0]<L'1' || choice[0]>L'8')
            throw std::invalid_argument("Use from 1 to 8 processing threads");
        threads = choice[0]-L'0';
    }
    const fs::path input = argv[1], report = argv[2];
    if(fs::exists(report) || (argc>=4 && fs::exists(argv[3])))
        throw std::runtime_error("Expected new files");
    auto start = std::chrono::steady_clock::now();
    PairStream stream(input);
    const auto count = stream.count;
    // Bound memory for independent BVHs. Large meshes may use fewer workers.
    const auto total = (stream.cloth.triangles.size()+stream.body.triangles.size())/3;
    const auto capacity = std::max(1u,static_cast<unsigned>(3000000/total));
    threads = std::min({threads,count,capacity});
    SampleOutput out(report);
    std::unique_ptr<SampleOutput> points;
    if(argc>=4) points = std::make_unique<SampleOutput>(fs::path(argv[3]));
    std::vector<std::array<Clearance,3>> rows(count);
    std::atomic<std::uint32_t> next{0};
    std::atomic<bool> failed{false};
    auto process = [&](PairStream& data) {
        try
        {
            // Equal tree partitions and tie witnesses on every worker.
            data.frame(0);
            while(!failed)
            {
                const auto k = next.fetch_add(1);
                if(k >= count) break;
                rows[k] = data.measure(k,points.get());
            }
        }
        catch(...)
        {
            failed = true;
            throw;
        }
    };
    std::vector<std::future<void>> tasks;
    for(unsigned i = 1; i < threads; ++i)
        tasks.push_back(std::async(std::launch::async,[&] {
            PairStream local(input);
            process(local);
        }));
    process(stream);
    for(auto& f : tasks) f.get();
    std::ostringstream csv;
    csv << "sample,garment_mm,garment_i,garment_j,body_mm,body_i,body_j,gap_mm,face_a,face_b\r\n"
        << std::setprecision(12);
    for(std::uint32_t k = 0; k < count; ++k)
    {
        csv << k;
        for(const auto& result : rows[k]) print(csv,result);
        csv << "\r\n";
    }
    const auto bytes = csv.str();
    out.write(0,bytes.data(),bytes.size());
    auto seconds = std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
    std::cout << "Inspected " << count << " surface pairs, " << threads << " threads, "
              << seconds << " seconds\n";
    return 0;
}
catch(const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
