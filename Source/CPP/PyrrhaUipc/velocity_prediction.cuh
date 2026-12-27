#pragma once

// Included once by the patched IPC engine in the pinned libuipc build.
#include <finite_element/finite_element_method.h>
#include <time_integrator/bdf1_flag.h>
#include <uipc/geometry/geometry_slot.h>
#include <algorithm>
#include <cmath>

namespace uipc::backend::cuda
{
namespace
{
// Non-deferred FEM retrieval handles per-axis locks. Full pins also
// need the entire displacement cleared, even on the first substep.
__global__ void project_pinned_displacements(cuda_tool::BufferView<Vector3>  dxs,
                                             cuda_tool::CBufferView<IndexT> fixed,
                                             int count)
{
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if(i < count && fixed(i))
        dxs(i).setZero();
}

__device__ Vector3 project_displacement(Vector3 dx, int i,
                                        cuda_tool::CBufferView<IndexT> fixed,
                                        cuda_tool::CBufferView<Vector3i> fixed_dofs)
{
    if(fixed(i))
        dx.setZero();
    if(fixed_dofs.size())
        for(int axis = 0; axis < 3; ++axis)
            if(fixed_dofs(i)(axis))
                dx(axis) = 0;
    return dx;
}

// Bound the acceleration correction to 21% of speed. A sudden stop
// should not carry the previous velocity through a new contact.
__global__ void predict_displacements(cuda_tool::BufferView<Vector3>   dxs,
                                      cuda_tool::CBufferView<Vector3>  velocities,
                                      cuda_tool::CBufferView<IndexT>   fixed,
                                      cuda_tool::CBufferView<Vector3i> fixed_dofs,
                                      cuda_tool::BufferView<Vector3>   previous,
                                      bool extrapolate, Float dt, int count)
{
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if(i >= count)
        return;

    const Vector3 v = velocities(i);
    Vector3 dx = dt * v;
    if(extrapolate)
    {
        const Vector3 dv = v - previous(i);
        const Float speed = ::sqrt(v.squaredNorm() + 1e-16);
        const Float change = ::sqrt(dv.squaredNorm() + 1e-16);
        const Float weight = ::fmin(1.0, 0.3 * speed / change);
        dx += 0.7 * dt * weight * dv;
    }
    previous(i) = v;

    dxs(i) = project_displacement(dx, i, fixed, fixed_dofs);
}

// Keep the two previous Newton positions inside this substep.
// The first call seeds the history. Later calls extrapolate from
// the accepted current position and the start of the previous step.
__global__ void extrapolate_newton(cuda_tool::BufferView<Vector3>   dxs,
                                   cuda_tool::CBufferView<Vector3>  positions,
                                   cuda_tool::CBufferView<Vector3>  starts,
                                   cuda_tool::CBufferView<IndexT>   fixed,
                                   cuda_tool::CBufferView<Vector3i> fixed_dofs,
                                   cuda_tool::BufferView<Vector3>   history,
                                   Float weight, int count)
{
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if(i >= count)
        return;
    if(weight > 0.0)
    {
        const Vector3 dx = weight * (positions(i) - history(i));
        dxs(i) = project_displacement(dx, i, fixed, fixed_dofs);
    }
    history(i) = starts(i);
}
}  // namespace

// Keep the velocity history with this world. Cloth and animated
// colliders participate in one sweep in the engine's vertex order.
class PyrrhaVelocityPrediction final : public SimSystem
{
  public:
    using SimSystem::SimSystem;

    void project_pins(cuda_tool::BufferView<Vector3> dxs,
                      cuda_tool::CBufferView<IndexT> fixed) const
    {
        const int count = static_cast<int>(dxs.size());
        constexpr int block = 256;
        if(count)
            project_pinned_displacements<<<(count + block - 1) / block, block>>>(dxs, fixed, count);
    }

    void predict(SizeT frame, Float dt, cuda_tool::BufferView<Vector3> dxs,
                 const FiniteElementMethod& fem)
    {
        const int n = static_cast<int>(dxs.size());
        const bool extrapolate = lastFrame + 1 == frame && previous.size() == dxs.size();
        if(previous.size() != dxs.size())
            previous.resize_discard(dxs.size());
        lastFrame = frame;
        constexpr int block = 256;
        predict_displacements<<<(n + block - 1) / block, block>>>(
            dxs, fem.vs(), fem.is_fixed(), fem.fixed_dofs(), previous.view(), extrapolate, dt, n);
    }

    // Local to one Newton loop. A failed trial discards momentum and
    // leaves two ordinary Newton updates before the next extrapolation.
    struct Extrapolation
    {
        IndexT next  = 2;  // zero-based index of the first extrapolated update
        Float  omega = 1.0;

        Float advance()
        {
            // Damped start of the Chebyshev recurrence (Wang, 2015).
            // Use a conservative fixed coefficient for the trial.
            constexpr Float rho = 0.96;
            omega = 4.0 / (4.0 - rho * rho * omega);
            return omega - 1.0;
        }

        void restart(IndexT iteration)
        {
            next  = iteration + 3;
            omega = 1.0;
        }
    };

    // Allocate the extra buffer only on a slow substep. Its contents
    // are seeded again on every substep and after each restart.
    void extrapolate(cuda_tool::BufferView<Vector3> dxs,
                     cuda_tool::CBufferView<Vector3> starts,
                     const FiniteElementMethod& fem, Float weight)
    {
        const int n = static_cast<int>(dxs.size());
        if(newtonHistory.size() != dxs.size())
            newtonHistory.resize_discard(dxs.size());
        constexpr int block = 256;
        extrapolate_newton<<<(n + block - 1) / block, block>>>(
            dxs, fem.xs(), starts, fem.is_fixed(), fem.fixed_dofs(),
            newtonHistory.view(), weight, n);
    }

  private:
    void do_build() override { require<BDF1Flag>(); }

    // On recovery, discard the velocity history and predict
    // from the saved BDF1 velocity. The Newton history is local to one solve.
    void do_apply_recover(RecoverInfo&) override { lastFrame = 0; }

    SizeT lastFrame = 0;
    cuda_tool::DeviceBuffer<Vector3> previous;
    cuda_tool::DeviceBuffer<Vector3> newtonHistory;
};
}  // namespace uipc::backend::cuda

namespace uipc::backend
{
template <>
class SimSystemCreator<cuda::PyrrhaVelocityPrediction>
{
  public:
    static U<cuda::PyrrhaVelocityPrediction> create(cuda::SimEngine& engine)
    {
        for(const auto& slot : engine.world().scene().geometries())
        {
            auto setting = slot->geometry().meta().find<IndexT>("pyrrha/velocity_prediction");
            if(setting && setting->view()[0])
                return uipc::make_unique<cuda::PyrrhaVelocityPrediction>(engine);
        }
        return nullptr;
    }
};
}  // namespace uipc::backend

namespace uipc::backend::cuda
{
REGISTER_SIM_SYSTEM(PyrrhaVelocityPrediction);
}  // namespace uipc::backend::cuda
