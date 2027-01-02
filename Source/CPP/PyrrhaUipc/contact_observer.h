#pragma once

#ifndef PYRRHA_CLOTH_STUDY
#error "Contact observation is reserved for the native study targets."
#endif

#include <Eigen/Core>
#include <array>
#include <span>
#include <pyrrha/job.h>

namespace uipc::core { class ContactSystemFeature; }

namespace pyrrha::physics
{
// A probe may request an interval of accepted states and one additional
// update for the last frozen friction set. No positions survive the callback.
// At step zero only the rest positions and targets are available.
class ContactWindow
{
public:
    struct Block
    {
        int offset;
        std::span<const Eigen::Vector3d> positions;
    };
    int first = 0, last = -1; // Inclusive. The caller includes the successor if it exists.
    virtual ~ContactWindow() = default;
    virtual void sample(int step, uipc::core::ContactSystemFeature& contact,
                        std::span<const Block> blocks, const std::vector<ContactFrame>& bodies) = 0;
};

// Optional read-only diagnostics for native studies. Both callbacks run on
// the solver thread. All views expire on return. Block 0 is cloth, followed
// by the collision surfaces in capture order.
class ContactObserver
{
public:
    virtual ~ContactObserver() = default;
    virtual void accepted(int step, int block, std::span<const Eigen::Vector3d> positions) = 0;

    // Indices address the concatenated blocks above. Include zero-gradient
    // entries to retain the frozen candidate set, even on sticking contacts.
    // The force is from the last assembly BEFORE the final Newton update.
    virtual void assembled(int step, char kind, int primitive,
                           const std::array<int,4>& indices,
                           const Eigen::Vector3d& clothForce,
                           const Eigen::Vector3d& bodyForce) = 0;
};
}
