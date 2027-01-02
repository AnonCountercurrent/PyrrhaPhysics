"""Persist previous BDF1 velocity in the study DLL only.

The installed predictor intentionally restarts after recovery. This experiment
tests the omitted acceleration term on a known active, FEM-only prediction
path. A cut before step 2 or on an inactive path is outside that experiment.
"""
from isolated import modify


def with_history(source):
    s = modify(source, "#include <cmath>", "#include <cmath>\n#include <utils/dump_utils.h>")
    return modify(s, """    void do_build() override { require<BDF1Flag>(); }

    // On recovery, discard the velocity history and predict
    // from the saved BDF1 velocity. The Newton history is local to one solve.
    void do_apply_recover(RecoverInfo&) override { lastFrame = 0; }""",
    """    FiniteElementMethod* owner = nullptr;
    BufferDump saved;

    void do_build() override
    {
        require<BDF1Flag>();
        owner = &require<FiniteElementMethod>();
    }

    template<class Info>
    std::string filename(const Info& info)
    {
        return fmt::format("{}prediction_v.{}", info.dump_path("src/backends/cuda/engine/prediction.cu"), info.frame());
    }

    bool do_dump(DumpInfo& info) override
    {
        return lastFrame == info.frame() && lastFrame > 1 && previous.size() == owner->vs().size()
               && saved.dump(filename(info), previous);
    }

    bool do_try_recover(RecoverInfo& info) override
    {
        return info.frame() > 1 && saved.load_records<Vector3>(filename(info))
               && saved.view<Vector3>().size() == owner->vs().size() && owner->vs().size();
    }

    void do_apply_recover(RecoverInfo& info) override
    {
        saved.apply_to(previous);
        lastFrame = info.frame();
    }

    void do_clear_recover(RecoverInfo&) override { saved.clean_up(); }""")
