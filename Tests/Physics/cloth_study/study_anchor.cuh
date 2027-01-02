#pragma once
// Research-only interface shared by the overlaid CUDA translation units.
#include <contact_system/contact_models/ipc_simplex_frictional_contact_energy.h>

namespace uipc::backend::cuda::study
{
struct Frozen
{
    Float u, v, yield; // displacement in metres
    int moving;
};

void start_step(int step, cuda_tool::CBufferView<Vector3> previous,
                cuda_tool::CBufferView<Vector3> rest);
void freeze(const IPCSimplexFrictionalContactLaggedLaunchInfo& info);
void accept_step(int step, cuda_tool::CBufferView<Vector3> converged);
const Frozen* snapshot();
bool active();
int epoch();

inline __device__ Float potential(const Vector2& y, Float limit, Float delta)
{
    const Float sq = y.squaredNorm();
    return sq <= delta*delta ? limit*sq/(2*delta) : limit*(sqrt(sq)-delta*.5);
}

inline __device__ Vector2 gradient(const Vector2& y, Float limit, Float delta)
{
    const Float r = y.norm();
    return (limit/(r <= delta ? delta : r))*y;
}

inline __device__ Matrix2x2 tangent(const Vector2& y, Float limit, Float delta)
{
    const Float sq = y.squaredNorm();
    if(sq <= delta*delta)
        return (limit/delta)*Matrix2x2::Identity();
    Vector2 orthogonal{-y[1], y[0]};
    return (limit/(sq*sqrt(sq)))*(orthogonal*orthogonal.transpose());
}

// Co-rotating point-to-triangle tangent chart. The two material edge
// coordinates stay fixed throughout the Newton solve. J includes the
// change of the triangle's orthonormal frame with the trial position.
struct Chart
{
    Vector3 u, v, n;
    Float length, height, skew;

    __host__ __device__ Chart(const Vector3& a, const Vector3& b, const Vector3& c)
    {
        const Vector3 ab = b-a;
        const Vector3 ac = c-a;
        length = ab.norm();
        u = ab/length;
        skew = ac.dot(u);
        v = ac-skew*u;
        height = v.norm();
        v /= height;
        n = u.cross(v);
    }

    __host__ __device__ Vector2 tangent_coords(const Vector3& x) const
    {
        return {u.dot(x),v.dot(x)};
    }

    __host__ __device__ Vector3 rotate(const Vector2& x) const
    {
        return x[0]*u+x[1]*v;
    }

    // Transposes of the four 2 x 3 blocks of J.
    __device__ void jacobian(Matrix<Float,3,2> (&J)[4], const Vector3& r,
                             const Vector2& w) const
    {
        J[0].col(0) = u;
        J[0].col(1) = v;
        J[2] = -w[0]*J[0];
        J[3] = -w[1]*J[0];
        const Float z = n.dot(r);
        J[2].col(0) += (v.dot(r)*v+z*n)/length;
        J[2].col(1) -= (u.dot(r)*v+(skew*z/height)*n)/length;
        J[3].col(1) += (z/height)*n;
        J[1] = -J[0]-J[2]-J[3];
    }
};

inline __device__ Vector3 offset(const Vector3& p, const Vector3& a, const Vector3& b,
                                const Vector3& c, const Vector2& w)
{
    return p-a-w[0]*(b-a)-w[1]*(c-a);
}
}  // namespace uipc::backend::cuda::study
