#pragma once
#include <pyrrha/fit_clip.h>
#include <maya/MPxNode.h>
#include <maya/MTypeId.h>
#include <maya/MSyntax.h>

namespace pyrrha::maya
{
struct ClipSource
{
    MObject shape;
    FitClipInfo info;
    std::string hash;
};

ClipSource consumeCheckedClip(const MString& token);
void* previewClipCommand();
MSyntax previewClipSyntax();
fs::path playbackRoot();
void dirtyClipPreviews();

class ClipNode final : public MPxNode
{
    struct Reader;
    std::unique_ptr<Reader> reader;

  public:
    inline static const MTypeId id{0x0007a517}; // development only
    inline static constexpr auto name = "pyrFitClip";
    inline static MObject input, time, inverse, package, hash, bound, enabled;
    inline static MObject output, status, valid, errorMm;
    ClipNode();
    ~ClipNode() override;
    static void* create() { return new ClipNode; }
    static MStatus initialize();
    MStatus compute(const MPlug& plug, MDataBlock& data) override;
};
}
