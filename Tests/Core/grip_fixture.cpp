// Published sample grids with a fixed painted vertex, overlapping drives
// and an optional collider. No CUDA solver or Maya installation required.
#include <pyrrha/job.h>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if(argc!=6) throw std::runtime_error("Expected path, grid width, intervals, substeps and collider flag");
        fs::path folder=argv[1];
        const auto width=std::stoi(argv[2]), frames=std::stoi(argv[3]), sub=std::stoi(argv[4]);
        const bool body=std::stoi(argv[5])!=0;
        if(width<2 || width>256 || frames<1 || frames>4096 || sub<1 || sub>8 ||
           1LL*frames*sub*width*width>10000000)
            throw std::runtime_error("Invalid test size");
        Spec s;
        s.backend="uipc.cuda";
        s.clothId="cloth";
        s.jobId=folder.filename().u8string();
        s.vertices=width*width;
        s.start=-2;
        s.end=s.start+frames;
        auto& p=s.physics.emplace();
        p.restFrame=s.start;
        p.substeps=sub;
        p.fixed={0};
        p.drives={{"a","attach",0,1},{"hand","grab",-1,s.vertices,0,2}};
        Positions rest;
        Indices faces;
        DriveMap map{{1},{1}};
        for(unsigned i=0;i<s.vertices;++i)
        {
            rest.insert(rest.end(),{(i%width)*.005f,.001f,(i/width)*.005f});
            map.vertices.push_back(i);
            map.weights.push_back(.5f);
            const unsigned w=width;
            if(i%w && i>=w) faces.insert(faces.end(),{i-w-1,i-1,i, i-w-1,i,i-w});
        }
        Positions floor{-2,0,-2, -2,0,2, 2,0,2, 2,0,-2};
        Indices square{0,1,2, 2,3,0};
        std::vector<Indices> surfaces;
        if(body)
        {
            p.colliders={{"floor",4,2,topologyHash(4,square)}};
            surfaces.push_back(square);
        }
        Capture capture(folder,s,faces,surfaces,map);
        for(int i=0;i<=frames*sub;++i)
        {
            if(i%sub==0) capture.append(rest);
            if(body) capture.appendMotion(floor);
            DriveSample row;
            row.strengths={1.f,i==0 ? .25f : i==frames*sub ? 0.f : 1.f};
            row.targets.assign(rest.begin()+3,rest.begin()+6);
            row.targets.insert(row.targets.end(),rest.begin(),rest.end());
            row.targets[3]+=1; // A painted fixed point cannot win.
            row.targets[6]+=i==3 ? .003f : .001f;
            capture.appendDrives(row);
        }
        auto job=capture.finish();
        Output output(job,sub>1);
        for(int i=0;i<=frames*sub;++i)
        {
            if(i%sub) output.intermediate(i,rest);
            else if(body) output.append(rest,{{floor,floor}});
            else output.append(rest);
        }
        output.finish("fixture");
    }
    catch(const std::exception& e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
