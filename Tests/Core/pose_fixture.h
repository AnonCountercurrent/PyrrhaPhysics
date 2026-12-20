#pragma once
#include "mesh_io.h"

namespace fixture
{
template<class T> std::vector<T> values(const fs::path& path, std::size_t count)
{
    std::ifstream stream(path,std::ios::binary);
    auto data = fixture::readVector<T>(stream,count);
    if(stream.peek()!=EOF) throw std::runtime_error("Unexpected extra attributes");
    return data;
}

struct Pose
{
    std::vector<double> xyz;
    Positions normals,tangent,across;
    Pose(fs::path path, const std::string& mesh, const fixture::Mesh& base)
    {
        std::size_t count = base.faces.size()*3;
        xyz = values<double>(path/(mesh+"-pointsCm.bin"),base.points.size());
        for(auto& c : xyz) c*=.01;
        normals = values<float>(path/(mesh+"-normals.bin"),count);
        if(mesh!="high")
        {
            tangent = values<float>(path/(mesh+"-tangent.bin"),count);
            across = values<float>(path/(mesh+"-across.bin"),count);
        }
    }
};
}
