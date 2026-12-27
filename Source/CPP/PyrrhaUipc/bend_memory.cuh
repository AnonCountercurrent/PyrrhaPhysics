#pragma once

// Compiled only with the patched discrete-shell implementation. The solver
// retrieves once per accepted substep. Newton and line-search trial positions
// never update the material history.
namespace uipc::backend::cuda
{
namespace
{
__global__ void advance_bend_memory(cuda_tool::CBufferView<Vector4i> hinges,
                                    cuda_tool::CBufferView<Vector3> x,
                                    cuda_tool::CBufferView<Float> heights,
                                    cuda_tool::CBufferView<Float> initial,
                                    cuda_tool::BufferView<Float> rest,
                                    int first, int count, Float yieldCurvature,
                                    Float fraction, Float limit)
{
    const int local = blockIdx.x * blockDim.x + threadIdx.x;
    if(local >= count) return;
    const int i = first + local;
    const auto s = hinges(i);
    Float angle;
    dihedral_angle(x(s[0]), x(s[1]), x(s[2]), x(s[3]), angle);

    // Twice h_bar is the centroid spacing across this edge in the
    // unfolded pair. A yield curvature therefore scales with mesh size.
    const Float yield = 2 * heights(i) * yieldCurvature;
    const Float error = angle - rest(i);
    if(abs(error) <= yield) return;
    const Float next = rest(i) + fraction * (error - copysign(yield, error));
    const Float base = initial.size() ? initial(local) : Float(0);
    rest(i) = fmin(base + limit, fmax(base - limit, next));
}
}
}
