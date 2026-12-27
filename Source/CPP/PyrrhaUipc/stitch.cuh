#pragma once

// Timed Pyrrha seams share the SDK's assembly pass with ordinary harmonic
// springs. They never change the energy or timing of prestress terms.
namespace uipc::backend::cuda
{
namespace
{
struct Thread
{
    Vector3i ids; // vertex and an opposite edge. A point uses ids[1] only.
    Float mix, stiffness, length;
    Vector4 schedule; // start boundary, duration, last active step, initial length

    // Energy and derivatives must agree on the current free length across
    // every Newton iteration and line search. Negative means inactive.
    __device__ Float freeLength(Float step) const
    {
        const auto& s = schedule;
        if(step <= s[0] || (s[2] > 0 && step > s[2])) return -1;
        if(step >= s[0] + s[1]) return length;
        const Float t = (step - s[0]) / s[1];
        return length + (s[3] - length) * ((1 - t) * (1 - t) * (1 + 2 * t));
    }

    template<int N>
    __device__ Vector3 delta(cuda_tool::CBufferView<Vector3> xs) const
    {
        Vector3 d = xs(ids[0]) - xs(ids[1]);
        if constexpr(N == 3) d -= mix * (xs(ids[2]) - xs(ids[1]));
        return d;
    }
};

template<int N>
__global__ void thread_energy(cuda_tool::CBufferView<Thread> items, int offset, Float step, Float dt2,
                              cuda_tool::CBufferView<Vector3> xs, cuda_tool::BufferView<Float> energies)
{
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if(i >= items.size()) return;
    const auto& t = items(i);
    const Float l = t.freeLength(step);
    const Float stretch = l < 0 ? 0 : t.delta<N>(xs).norm() - l;
    energies(offset + i) = stretch > 0 ? 0.5 * t.stiffness * dt2 * stretch * stretch : 0;
}

template<int N, class Hessians>
__global__ void thread_derivatives(cuda_tool::CBufferView<Thread> items, int g0, int h0, Float step,
                                   Float dt2, cuda_tool::CBufferView<Vector3> xs,
                                   cuda_tool::DoubletVectorView<Float, 3> gradients, Hessians hessians)
{
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if(i >= items.size()) return;
    const auto& t = items(i);
    const Vector3 d = t.delta<N>(xs);
    const Float r2 = d.squaredNorm();
    const Float l = t.freeLength(step);
    const bool taut = l >= 0 && (l == 0 || r2 > l*l);
    const Float k = taut ? t.stiffness * dt2 : 0;
    const Float ratio = taut && l > 0 ? l / sqrt(r2) : 0;
    const Float tangential = k * (1 - ratio);
    const Vector3 g = tangential * d;
    const Float weights[3] = {1, t.mix - 1, -t.mix};
#pragma unroll
    for(int a = 0; a < N; ++a)
    {
        const Vector3 value = weights[a] * g;
        gradients(g0 + i*N + a).write(t.ids[a], value);
    }
    if constexpr(!std::is_same_v<Hessians, std::nullptr_t>)
    {
        // Squared distance to a ball is convex. Each 3x3 block is a
        // scaled copy of the radial Hessian. No eigenprojection is needed.
        Matrix3x3 block = tangential * Matrix3x3::Identity();
        if(ratio > 0) block += (k * ratio / r2) * (d * d.transpose());
        int entry = h0 + i * N * (N + 1) / 2;
#pragma unroll
        for(int a = 0; a < N; ++a)
#pragma unroll
            for(int b = a; b < N; ++b)
            {
                const IndexT u = t.ids[a], v = t.ids[b];
                const Matrix3x3 value = (weights[a] * weights[b]) * block;
                hessians(entry++).write(u < v ? u : v, u < v ? v : u, value);
            }
    }
}

template<int N>
struct ThreadBatch
{
    vector<Thread> host;
    cuda_tool::DeviceBuffer<Thread> device;
    static constexpr int width = 128;
    SizeT size() const { return host.size(); }
    SizeT gradients() const { return size() * N; }
    SizeT hessians() const { return size() * N * (N + 1) / 2; }

    void upload()
    {
        if(size()) device.copy_from(host);
    }

    void energy(InterPrimitiveConstitution::ComputeEnergyInfo& info, SizeT offset, Float step)
    {
        if(!size()) return;
        thread_energy<N><<<(size() + width - 1) / width, width, 0, info.stream()>>>(
            device.cview(), offset, step, info.dt() * info.dt(), info.positions(), info.energies());
    }

    void assemble(InterPrimitiveConstitution::ComputeGradientHessianInfo& info,
                  SizeT g0, SizeT h0, Float step)
    {
        if(!size()) return;
        auto launch = [&](auto h) {
            thread_derivatives<N><<<(size() + width - 1) / width, width>>>(
                device.cview(), g0, h0, step, info.dt() * info.dt(), info.positions(), info.gradients(), h);
        };
        if(info.gradient_only()) launch(nullptr);
        else launch(info.hessians());
    }
};

struct TimedThreads
{
    ThreadBatch<2> points;
    ThreadBatch<3> edges;

    bool read(geometry::Geometry& geo, IndexT left, IndexT right)
    {
        auto timing = geo.instances().find<Vector4>("pyrrha/stitch");
        if(!timing) return false;
        const auto pairs = geo.instances().find<Vector2i>(builtin::topo)->view();
        const auto weights = geo.instances().find<Float>("kappa")->view();
        const auto lengths = geo.instances().find<Float>("rest_length")->view();
        const auto edge = geo.instances().find<Vector2>("pyrrha/edge")->view();
        const auto time = timing->view();
        for(SizeT i = 0; i < pairs.size(); ++i)
        {
            const Vector3i ids{left + pairs[i][0], right + pairs[i][1], right + IndexT(edge[i][0])};
            auto& batch = edge[i][1] == 0 ? points.host : edges.host;
            batch.push_back({ids, edge[i][1], weights[i], lengths[i], time[i]});
        }
        return true;
    }
};
}
}
