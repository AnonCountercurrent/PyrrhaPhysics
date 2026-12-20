// Candidate measurements on fixed, oriented sleeve and body samples.
// The input and result buffers live in fresh, private test directories.
#include <pyrrha/wrap_check.h>
#include "mesh_io.h"
#include "surface_tree.h"

#include <iomanip>
#include <iostream>

namespace
{
using namespace pyrrha;
using namespace pyrrha::geometry;

struct Self
{
    std::size_t crossings = 0;
    double distance = std::numeric_limits<double>::infinity();
    std::size_t a = 0,b = 0;

    explicit Self(SurfaceView mesh)
    {
        SurfaceTree index(mesh);
        for(std::size_t f = 0; f<mesh.triangles.size()/3; ++f)
        {
            Face tri(mesh,f);
            index.visitClosest(Box(tri),distance,[&](std::size_t g,const Face& other,double& bound) {
                if(g <= f) return;
                for(int j=0;j<3;++j)
                    for(int k=0;k<3;++k)
                        if(mesh.triangles[3*f+j]==mesh.triangles[3*g+k]) return;
                auto d2 = distance2(tri,other);
                if(d2==0) ++crossings;
                if(d2<bound)
                {
                    bound=d2;
                    a=f;
                    b=g;
                }
            });
        }
        distance = std::sqrt(distance);
    }
};

void inspect(SurfaceView candidate,SurfaceView body,double gap,double budget,std::ofstream& out)
{
    validateSurface(candidate.positions,candidate.triangles);
    auto result = checkWrap(candidate,{{body,gap}},{budget,{},48});
    Self before(candidate);
    std::cout << int(result.state) << ',' << result.passes << ',' << 1000*result.before[0].distance
              << ',' << before.crossings << ',' << 1000*before.distance << ','
              << 1000*result.displacement.distance;
    if(!result.output.empty())
    {
        SurfaceView adjusted{result.output,candidate.triangles};
        Self after(adjusted);
        std::cout << ',' << 1000*surfaceDistance(adjusted,body).distance << ',' << after.crossings
                  << ',' << 1000*after.distance << ',' << after.a << ',' << after.b;
        fixture::write(out,result.output);
    }
    std::cout << '\n';
}
}

int wmain(int argc,wchar_t** argv)
try
{
    using namespace fixture;
    if(argc!=3 || fs::exists(argv[2]))
        throw std::runtime_error("FitProbe input.bin new-file.bin");
    std::ifstream file(argv[1],std::ios::binary);
    const auto gap=read<double>(file),budget=read<double>(file);
    Mesh body(file);
    auto n=read<std::uint32_t>(file),m=read<std::uint32_t>(file),count=read<std::uint32_t>(file);
    if(n>2000000 || m>5000000 || !count || count>2000) throw std::runtime_error("Bad size");
    auto faces=readVector<std::uint32_t>(file,3*m);
    std::ofstream out(argv[2],std::ios::binary);
    std::cout << std::setprecision(15)
              << "state,passes,bodyBefore,cutsBefore,selfBefore,delta,body,cuts,self,first,second\n";
    for(std::size_t k=0;k<count;++k)
    {
        auto xyz=readVector<float>(file,3*n);
        inspect({xyz,faces},body.view(),gap,budget,out);
    }
    out.close();
    if(!out || file.peek()!=EOF) throw std::runtime_error("Fixture stream failed");
    return 0;
}
catch(const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
