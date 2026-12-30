#pragma once

// PyrrhaPhysics extension for the soft position constraint. Keep separate
// slots so each disk can coexist with point goals and other sliding targets.
namespace uipc::backend::cuda
{
namespace
{
struct SlideTarget
{
    IndexT vertex;
    Vector3 center, normal;
    Float radius, strength;
    bool oneSided;

    __device__ Vector3 residual(const Vector3& delta) const
    {
        // Hold is a soft lower bound along +normal. Above it the point
        // is free, including all tangential motion at any height.
        if(oneSided)
        {
            const Float height = normal.dot(delta);
            if(height >= 0) return Vector3::Zero();
            return normal * height;
        }
        const Vector3 perpendicular = normal * normal.dot(delta);
        const Vector3 tangent = delta - perpendicular;
        const Float length2 = tangent.squaredNorm();
        if(length2 <= radius * radius) return perpendicular;
        return delta - (radius / sqrt(length2)) * tangent;
    }

    // Hessian of half the squared distance to the disk. Inside its rim
    // there is no tangential force or stiffness, including at the centre.
    __device__ Matrix3x3 stiffness(const Vector3& delta) const
    {
        const auto nn = (normal * normal.transpose()).eval();
        if(oneSided)
        {
            // At the boundary choose the free-side generalized Hessian.
            if(normal.dot(delta) >= 0) return Matrix3x3::Zero();
            return nn;
        }
        const Vector3 tangent = delta - normal * normal.dot(delta);
        const Float length2 = tangent.squaredNorm();
        if(length2 <= radius * radius) return nn;
        const Float scale = radius / sqrt(length2);
        return (1 - scale) * Matrix3x3::Identity()
               + scale * (nn + (tangent * tangent.transpose()) / length2);
    }
};

__global__ void slide_energy(cuda_tool::CBufferView<SlideTarget> targets, IndexT base,
                             Float ratio, cuda_tool::CBufferView<Vector3> x,
                             cuda_tool::CBufferView<Vector3> prev,
                             cuda_tool::CBufferView<Float> masses,
                             cuda_tool::CBufferView<IndexT> fixed,
                             cuda_tool::BufferView<Float> energy)
{
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if(i >= targets.size()) return;
    const auto& t = targets(i);
    const auto v = t.vertex;
    const Vector3 delta = x(v) - lerp(prev(v), t.center, ratio);
    energy(base + i) = fixed(v) ? 0 : 0.5 * masses(v) * t.strength * t.residual(delta).squaredNorm();
}

template<class Hessians>
__global__ void slide_derivatives(cuda_tool::CBufferView<SlideTarget> targets, IndexT base,
                                  Float ratio, cuda_tool::CBufferView<Vector3> x,
                                  cuda_tool::CBufferView<Vector3> prev,
                                  cuda_tool::CBufferView<Float> masses,
                                  cuda_tool::CBufferView<IndexT> fixed,
                                  cuda_tool::DoubletVectorView<Float, 3> gradient,
                                  Hessians hessian)
{
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if(i >= targets.size()) return;
    const auto& t = targets(i);
    const auto v = t.vertex;
    const Float k = fixed(v) ? 0 : masses(v) * t.strength;
    const Vector3 delta = x(v) - lerp(prev(v), t.center, ratio);
    const Vector3 g = k * t.residual(delta);
    gradient(base + i).write(v, g);
    if constexpr(!std::is_same_v<Hessians, std::nullptr_t>)
    {
        const Matrix3x3 H = k * t.stiffness(delta);
        hessian(base + i).write(v, v, H);
    }
}

class SlidingTargets
{
    vector<SlideTarget> active;
    cuda_tool::DeviceBuffer<SlideTarget> device;
    static constexpr int width = 128;

public:
    void clear() { active.clear(); }
    SizeT size() const { return active.size(); }

    void read(const geometry::Geometry& mesh, IndexT offset)
    {
        const auto attrs = mesh["pyrrha/slide"];
        if(!attrs) return;
        const auto ids = attrs->find<IndexT>("vertex")->view();
        const auto centers = attrs->find<Vector4>("center_strength")->view();
        const auto normals = attrs->find<Vector4>("normal_radius")->view();
        const auto holds = attrs->find<IndexT>("one_sided");
        for(SizeT i = 0; i < ids.size(); ++i)
        {
            if(centers[i][3] <= 0) continue;
            active.push_back({offset + ids[i], centers[i].head<3>(), normals[i].head<3>(),
                              normals[i][3], centers[i][3], holds && holds->view()[i] != 0});
        }
    }

    void upload()
    {
        if(active.empty()) return;
        device.resize_discard(active.size());
        device.view().copy_from(active.data());
    }

    void energy(FiniteElementAnimator::ComputeEnergyInfo& info, IndexT base)
    {
        if(active.empty()) return;
        slide_energy<<<(size() + width - 1) / width, width, 0, info.stream()>>>(
            device.cview(), base, info.substep_ratio(), info.xs(), info.x_prevs(),
            info.masses(), info.is_fixed(), info.energies());
    }

    void assemble(FiniteElementAnimator::ComputeGradientHessianInfo& info, IndexT base)
    {
        if(active.empty()) return;
        auto launch = [&](auto H) {
            slide_derivatives<<<(size() + width - 1) / width, width, 0, info.stream()>>>(
                device.cview(), base, info.substep_ratio(), info.xs(), info.x_prevs(),
                info.masses(), info.is_fixed(), info.gradients(), H);
        };
        if(info.gradient_only()) launch(nullptr);
        else launch(info.hessians());
    }
};
}
}
