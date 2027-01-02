#include "seam.h"
#include "verified_snapshot.h"

namespace pyrrha::review
{
namespace
{
void match(const Job& job, const RefinementMesh& m, const Pairing& plan, bool mirror)
{
    const auto& s=plan.stitch;
    const auto& spec=job.spec;
    const auto& p=*spec.physics;
    require(spec.backend=="uipc.cuda" && spec.start==plan.start && p.substeps==plan.substeps &&
            p.thickness==m.thickness && p.selfContact==m.selfContact &&
            m.triangles==job.triangles && inputFrame(job,spec.start)==m.positions,
            "The recorded simulation has a different start, material or topology");
    auto it=std::find_if(p.stitches.begin(),p.stitches.end(),[&](auto& t){return t.id==s.id;});
    require(it!=p.stitches.end(),"Stitch missing from the recorded version");
    const auto& t=*it;
    require(t.peer==(mirror ? plan.clothA : s.peer) && t.a==(mirror ? s.b : s.a) &&
            t.b==(mirror ? s.a : s.b) && t.arcA==(mirror ? s.arcB : s.arcA) &&
            t.arcB==(mirror ? s.arcA : s.arcB) && t.stiffness==s.stiffness && t.gap==s.gap &&
            t.delayFrames==s.delayFrames && t.closeFrames==s.closeFrames &&
            t.zipFrames==s.zipFrames && t.holdFrames==s.holdFrames,
            "The recorded stitch differs in direction, pairing or parameters");
}
}

// Maxima refer only to the selected, published whole frames. Keep the
// earliest frame of a tie. A mirrored capture is sampled exactly once.
Json gaps(const fs::path& file, const Json& q, const Pairing& p,
          const RefinementMesh& a, const RefinementMesh& b, const Checkpoint& check)
{
    require(!p.trial && p.enabled,"No simulated version of this pairing");
    VerifiedSnapshot saved(file,q,check);
    auto result=[&](const std::string& id, const RefinementMesh& mesh, bool mirror) -> const Result& {
        if(saved.job.spec.clothId==id)
        {
            match(saved.job,mesh,p,mirror);
            return saved.result;
        }
        require(saved.peerJob && saved.peerJob->spec.clothId==id,"Wrong second garment");
        match(*saved.peerJob,mesh,p,mirror);
        return *saved.peer;
    };
    const auto& left=result(p.clothA,a,false);
    const auto& right=p.stitch.peer.empty() ? left : result(p.clothB,b,true);
    const auto& first=q.at("first");
    const auto& last=q.at("last");
    require(first.is_number_integer() && last.is_number_integer() && first>=left.spec.start &&
            last<=left.spec.end && last>=first,"Choose a range within the recorded version");
    const auto begin=first.get<int>(), end=last.get<int>();
    require(static_cast<std::int64_t>(end)-begin<4096,"Choose at most 4096 frames");
    std::vector<double> peak(p.links.size(),-1);
    std::vector<int> when(p.links.size());
    for(int frame=begin;;++frame)
    {
        check();
        auto x=outputFrame(left,frame);
        auto y=p.stitch.peer.empty() ? Positions{} : outputFrame(right,frame);
        for(std::size_t i=0;i<p.links.size();++i)
        {
            if(i%4096==0) check();
            const auto gap=1000*threadLength(p.links[i],x,p.stitch.peer.empty() ? x : y);
            if(gap>peak[i]) { peak[i]=gap; when[i]=frame; }
        }
        if(frame==end) break;
    }
    return {{"job",saved.job.spec.jobId},{"hash",saved.result.outputHash},{"first",begin},{"last",end},
            {"maxMm",std::move(peak)},{"frame",std::move(when)}};
}
}
