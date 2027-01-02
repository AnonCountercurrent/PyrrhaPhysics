// Rebuild research inputs under a new directory using the standard serializers.
// Never modify a source manifest or copy a completion marker.
#include <pyrrha/drives.h>
#include <pyrrha/layers.h>
#include <fstream>
#include <iostream>
#include <memory>

namespace
{
using namespace pyrrha;

fs::path copy(const Job& input, const fs::path& path, bool predict, std::string garment = {},
              const fs::path& replacement = {})
{
    auto s = input.spec;
    if(!s.physics || s.physics->legacy) throw std::invalid_argument("Current physical capture required");
    s.jobId = path.filename().string();
    if(predict) s.physics->velocityPrediction = true;
    if(!garment.empty())
    {
        if(!s.physics->stitches.empty() || s.physics->secondMaterial)
            throw std::invalid_argument("Use unstitched uniform garment inputs");
        s.clothId = garment;
    }
    std::ifstream targets;
    if(!replacement.empty())
    {
        if(!s.hasDrives() || fs::file_size(replacement) !=
               s.stepSamples()*input.driveMap.vertices.size()*3*sizeof(float))
            throw std::invalid_argument("Unexpected replacement target stream");
        targets.exceptions(std::ios::failbit | std::ios::badbit);
        targets.open(replacement, std::ios::binary);
    }
    Capture out(path,s,input.triangles,input.colliderTriangles,input.driveMap);
    std::unique_ptr<DriveReader> reads;
    DriveSample sample;
    if(s.hasDrives()) reads = std::make_unique<DriveReader>(input);
    for(std::uint64_t i = 0; i < s.stepSamples(); ++i)
    {
        if(i%s.physics->substeps == 0)
            out.append(inputFrame(input,s.start+static_cast<int>(i/s.physics->substeps)));
        if(s.hasMotion()) out.appendMotion(motionSample(input,i));
        if(reads)
        {
            reads->read(i,sample);
            if(targets.is_open())
                targets.read(reinterpret_cast<char*>(sample.targets.data()),
                             static_cast<std::streamsize>(sample.targets.size()*sizeof(float)));
            out.appendDrives(sample);
        }
    }
    auto result = out.finish();
    std::cout << s.jobId << " " << result.inputHash << '\n';
    return result.directory/"job.json";
}
}

int wmain(int argc,wchar_t** argv)
{
    using namespace pyrrha;
    try
    {
        if(argc == 4 && std::wstring(argv[1]) == L"predict")
        {
            auto p = fs::absolute(argv[3]);
            if(fs::exists(p)) throw std::invalid_argument("Use a new directory");
            copy(loadJob(fs::absolute(argv[2])),p,true);
        }
        else if(argc == 5 && std::wstring(argv[1]) == L"targets")
        {
            const auto p = fs::absolute(argv[4]);
            if(fs::exists(p)) throw std::invalid_argument("Use a new directory");
            copy(loadJob(fs::absolute(argv[2])),p,false,{},fs::absolute(argv[3]));
        }
        else if(argc == 5 && std::wstring(argv[1]) == L"swap")
        {
            auto root = fs::absolute(argv[4]);
            if(!fs::create_directories(root)) throw std::invalid_argument("Use a new directory");
            const auto a = loadJob(fs::absolute(argv[2]));
            const auto b = loadJob(fs::absolute(argv[3]));
            if(a.spec.clothId >= b.spec.clothId)
                throw std::invalid_argument("Pass the original lower-identity garment first");
            const auto x = copy(a,root/"first",false,"studyB");
            const auto y = copy(b,root/"second",false,"studyA");
            auto pair = prepareLayers({x,y},root/"simulation");
            if(pair.inputs[0].spec.clothId != "studyA" || pair.offsets[1].vertex != b.spec.vertices)
                throw std::runtime_error("Block order unchanged");
            std::cout << "swapped " << pair.simulation.inputHash << '\n';
        }
        else throw std::invalid_argument("predict MANIFEST NEW_DIR | swap FIRST SECOND NEW_DIR | targets MANIFEST STREAM NEW_DIR");
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
