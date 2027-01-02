#pragma once
// Independent host copy of the actual convergence check. Small diagnostic
// scenes only, one solve in a fresh directory. This synchronizes the device.
#include <cmath>
#include <fstream>
#include <iomanip>
#include <stdexcept>
#include <string>
#include <vector>

namespace uipc::backend::cuda::study
{
class TranslationLog
{
    std::ofstream values;
    size_t count = 0;
    std::vector<Vector3> points;

    template<typename View>
    void read(View src)
    {
        if(!src.size()) throw std::runtime_error("Missing translation buffer");
        points.resize(src.size());
        const auto result = cudaMemcpy(points.data(),src.data(),sizeof(Vector3)*src.size(),
                                       cudaMemcpyDeviceToHost);
        if(result != cudaSuccess) throw std::runtime_error(cudaGetErrorString(result));
    }

public:
    TranslationLog()
    {
        std::ifstream in("prediction.in");
        std::string mode;
        if(!(in >> mode) || mode != "trace") return;
        if(std::ifstream{"residuals.csv"} || std::ifstream{"residual-rest.csv"})
            throw std::runtime_error("Use an empty trace directory");
        values.exceptions(std::ios::failbit | std::ios::badbit);
        values.open("residuals.csv");
        values << "step,iteration,residualM,limitM,velocityMS,converged,point,axis,dx,dy,dz,hostMaxM,exceedingPoints\n"
               << std::setprecision(17);
    }

    void report(SizeT step, IndexT iteration, Float residual, Float limit,
                Float dt, bool passed, const GlobalVertexManager& vertices)
    {
        if(!values.is_open()) return;
        if(!count)
        {
            read(vertices.rest_positions());
            count = points.size();
            std::ofstream rest;
            rest.exceptions(std::ios::failbit | std::ios::badbit);
            rest.open("residual-rest.csv");
            rest << "point,x,y,z\n" << std::setprecision(17);
            for(size_t i=0; i<count; ++i)
                rest << i << ',' << points[i][0] << ',' << points[i][1] << ',' << points[i][2] << '\n';
        }
        read(vertices.displacements());
        if(count != points.size()) throw std::runtime_error("Vertex count changed while tracing");
        size_t point = 0, above = 0;
        int axis = 0;
        Float peak = 0;
        for(size_t i=0; i<count; ++i)
        {
            bool outside = false;
            for(int j=0; j<3; ++j)
            {
                const auto v = std::abs(points[i][j]);
                if(!std::isfinite(v)) throw std::runtime_error("Non-finite Newton direction");
                outside |= v > limit;
                if(v > peak)
                {
                    peak = v;
                    point = i;
                    axis = j;
                }
            }
            above += outside;
        }
        const Vector3& d = points[point];
        values << step << ',' << iteration+1 << ',' << residual << ',' << limit << ','
               << residual/dt << ',' << passed << ',' << point << ',' << axis << ','
               << d[0] << ',' << d[1] << ',' << d[2] << ',' << peak << ',' << above << '\n';
    }
};
}  // namespace uipc::backend::cuda::study
