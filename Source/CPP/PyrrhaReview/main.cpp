// Read-only motion checks, separate from the solver and texture publisher.
#include <pyrrha/stability.h>
#include <pyrrha/contact_gap.h>
#include <pyrrha/version.h>
#include "layer_review.h"
#include "compare.h"
#include "grip.h"
#include "preview.h"

#include <nlohmann/json.hpp>
#include <windows.h>

#include <array>
#include <chrono>
#include <cmath>
#include <iostream>
#include <limits>
#include <optional>
#include <set>
#include <string_view>

namespace
{
using namespace pyrrha;
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
struct Cancelled {};

void emit(const Json& doc)
{
    std::cout << doc.dump(-1,' ',true,Json::error_handler_t::replace) << std::endl;
}

using review::ReadGuard;
using review::require;

int number(const Json& value)
{
    require(value.is_number_integer(),"Expected an integer frame, vertex or interval count");
    if(value.is_number_unsigned())
        require(value.get<std::uint64_t>()<=std::numeric_limits<int>::max(),"Integer exceeds supported range");
    auto n = value.get<std::int64_t>();
    require(n>=std::numeric_limits<int>::min() && n<=std::numeric_limits<int>::max(),
            "Integer exceeds supported range");
    return static_cast<int>(n);
}

double limit(const Json& value)
{
    require(value.is_number(),"Expected a positive motion limit in millimetres");
    const double n = value.get<double>();
    require(n>0 && std::isfinite(n),"Expected a positive motion limit in millimetres");
    return n;
}

struct Request
{
    HoldRange range;
    Indices ids;
    std::string manifestHash,outputHash,clothId;
};

Request readRequest(const Checkpoint& cancel)
{
    std::string text;
    std::array<char,65536> block;
    while(std::cin.read(block.data(),block.size()) || std::cin.gcount())
    {
        cancel();
        text.append(block.data(),static_cast<std::size_t>(std::cin.gcount()));
        require(text.size()<=(128ull<<20),"Oversize motion request");
    }
    std::set<std::string> allowed = {"schemaVersion","manifestSha256","outputHash","clothId",
        "startFrame","endFrame","intervals","stepP95Mm","peakMm","driftP95Mm","vertices"};
    auto doc = Json::parse(text,[&](int depth,Json::parse_event_t event,Json& value) {
        require(depth<=2,"Nested fields are not supported");
        if(event==Json::parse_event_t::key)
            require(depth==1 && allowed.erase(value.get<std::string>())==1,"Unknown or repeated request field");
        return true;
    });
    require(doc.is_object() && number(doc.at("schemaVersion"))==1,"Unsupported motion request schema");
    Request request;
    request.manifestHash = doc.at("manifestSha256").get<std::string>();
    request.outputHash = doc.at("outputHash").get<std::string>();
    request.clothId = doc.at("clothId").get<std::string>();
    require(request.manifestHash.size()==64 && request.outputHash.size()==64
            && !request.clothId.empty() && request.clothId.size()<=128,"Missing result identity");
    auto& range = request.range;
    range.start = number(doc.at("startFrame"));
    range.end = number(doc.at("endFrame"));
    if(doc.contains("intervals")) range.intervals = number(doc.at("intervals"));
    if(doc.contains("stepP95Mm")) range.stepP95Mm = limit(doc.at("stepP95Mm"));
    if(doc.contains("peakMm")) range.peakMm = limit(doc.at("peakMm"));
    if(doc.contains("driftP95Mm")) range.driftP95Mm = limit(doc.at("driftP95Mm"));
    if(doc.contains("vertices"))
    {
        const auto& vertices = doc.at("vertices");
        require(vertices.is_array() && !vertices.empty() && vertices.size()<=10000000,
                "Specify at least one simulation vertex, or omit vertices");
        request.ids.reserve(vertices.size());
        for(const auto& item : vertices)
        {
            int n = number(item);
            require(n>=0,"Negative simulation vertex");
            request.ids.push_back(static_cast<std::uint32_t>(n));
        }
    }
    return request;
}


Json event(const Movement& m,double fps)
{
    const auto speed = m.mm*fps;
    require(std::isfinite(speed),"Unrepresentable motion speed");
    return {{"frame",m.frame},{"vertex",m.vertex},{"mm",m.mm},{"mmPerSecond",speed}};
}

Json report(const HoldReport& r,double fps)
{
    auto ends = Json::array();
    for(auto& span : r.passingEnds) ends.push_back({span.first,span.last});
    const auto& t = r.tail;
    const auto& d = r.fromFirst;
    auto offset = [](const Movement& m) -> Json {
        return {{"frame",m.frame},{"vertex",m.vertex},{"mm",m.mm}};
    };
    require(std::isfinite(t.stepP95Mm*fps),"Unrepresentable motion speed");
    return {{"vertices",r.vertices},{"windows",r.windows},{"passed",r.passed},
            {"runs",r.runs},{"passingEnds",std::move(ends)},{"twoWindows",r.twoWindows},
            {"firstPass",r.firstPass ? Json(*r.firstPass) : Json(nullptr)},
            {"firstReturn",r.firstReturn ? Json(*r.firstReturn) : Json(nullptr)},
            {"lastOverPeak",r.lastOverPeak ? event(*r.lastOverPeak,fps) : Json(nullptr)},
            {"worst",event(r.worst,fps)},
            {"fromFirst",{{"reference",d.reference},{"maxP95Mm",d.maxP95Mm},
                          {"p95Frame",d.percentileFrame},{"endP95Mm",d.endP95Mm},
                          {"peak",offset(d.peak)},{"drop",d.drop ? offset(*d.drop) : Json(nullptr)},
                          {"rise",d.rise ? offset(*d.rise) : Json(nullptr)}}},
            {"tail",{{"end",t.end},{"peak",event(t.peak,fps)},{"stepP95Mm",t.stepP95Mm},
                     {"stepP95MmPerSecond",t.stepP95Mm*fps},{"driftP95Mm",t.driftP95Mm},
                     {"passed",t.passed}}}};
}

Json contactRequest(bool gap, bool joint)
{
    std::array<char,4097> bytes{};
    std::cin.read(bytes.data(),bytes.size());
    auto size=std::cin.gcount();
    require(size>0 && size<=4096 && std::string_view(bytes.data(),size).find('\0')==std::string_view::npos,
            "Expected at most 4096 bytes of contact options");
    std::set<std::string> fields={"schemaVersion","recordSha256","jobId","inputHash","colliderId"};
    if(joint) fields.insert({"groupId","requestSha256"});
    if(gap) fields.insert("otherColliderId");
    else fields.insert({"mode","angleDegrees","radiusMm"});
    auto doc=Json::parse(bytes.data(),bytes.data()+size,[&](int depth,Json::parse_event_t event,Json& value) {
        require(depth<=1,"Unexpected nested contact parameter");
        if(event==Json::parse_event_t::key)
            require(depth==1 && fields.erase(value.get<std::string>())==1,"Unknown or repeated option");
        return true;
    });
    require(doc.is_object() && fields.empty() && number(doc.at("schemaVersion"))==1,
            "Missing or unsupported contact parameters");
    for(const char* field:{"recordSha256","inputHash","jobId","colliderId",gap?"otherColliderId":"mode"})
        require(doc.at(field).is_string() && !doc.at(field).get_ref<const std::string&>().empty(),
                "Invalid contact identity");
    if(gap)
    {
        require(doc.at("colliderId")!=doc.at("otherColliderId"),"Expected two different collider IDs");
        return doc;
    }
    auto& mode=doc.at("mode");
    require(mode=="target" || mode=="proxy" || mode=="tracking","Unknown inspection mode");
    int angle=number(doc.at("angleDegrees"));
    double radius=limit(doc.at("radiusMm"));
    require(angle>=0 && angle<180 && radius>=.01 && radius<=10000,
            "Expected a section angle of 0..179 degrees and half-width of 0.01..10000 mm");
    return doc;
}

std::size_t findCollider(const Json& list,const Json& id)
{
    std::size_t index=0;
    while(index<list.size() && list[index].at("id")!=id) ++index;
    require(index<list.size(),"Diagnostic collider not found");
    return index;
}

Json lineReport(const GapLine& line)
{
    constexpr std::array<const char*,7> states={"measured","empty","coincident","endpoint",
                                                "grazing","ambiguous","crowded"};
    Json hits=Json::array();
    for(const auto& hit:line.hits)
        hits.push_back({{"face",hit.face},{"vertices",hit.vertices},{"barycentric",hit.barycentric},
                        {"sign",hit.sign},{"distanceMm",hit.distanceMm}});
    const bool ready=line.state==GapState::Measured;
    return {{"state",states.at(static_cast<std::size_t>(line.state))},{"spanMm",line.spanMm},
            {"firstFace",line.firstFace},{"secondFace",line.secondFace},
            {"firstM",line.pair.first},{"secondM",line.pair.second},
            {"hits",std::move(hits)},{"selected",line.selected},
            {"requiredMm",ready?Json(line.requiredMm):Json(nullptr)},
            {"slackMm",ready?Json(line.slackMm):Json(nullptr)}};
}

Json gapReport(const ContactFailure& record,const Json& report,const Json& options,
               const Checkpoint& check)
{
    const auto& list=report.at("colliders");
    const auto gap=contactGap(record,findCollider(list,options.at("colliderId")),
                              findCollider(list,options.at("otherColliderId")),check);
    return {{"options",options},{"selfContact",gap.limits.selfContact},
            {"target",lineReport(gap.target)},{"proxy",lineReport(gap.proxy)}};
}

Json sectionReport(const ContactFailure& record,const Json& report,const Json& options,
                   const Checkpoint& check)
{
    const auto& list=report.at("colliders");
    const auto index=findCollider(list,options.at("colliderId"));
    const auto& mode=options.at("mode");
    auto focus=mode=="target" ? ContactFocus::Target :
               mode=="proxy" ? ContactFocus::Proxy : ContactFocus::Tracking;
    const auto section=contactSection(record,index,focus,number(options.at("angleDegrees")),
                                      limit(options.at("radiusMm")),check);
    Json surfaces=Json::array();
    constexpr std::array<const char*,4> kinds={"cut","tangent","edge","coplanar"};
    for(std::size_t i=0;i<section.surfaces.size();++i)
    {
        Json lines=Json::array();
        for(const auto& row:section.surfaces[i])
        {
            if(lines.size()%1024==0) check();
            lines.push_back({row.face,kinds.at(static_cast<std::size_t>(row.kind)),
                row.first[0],row.first[1],row.second[0],row.second[1]});
        }
        surfaces.push_back({{"type",!i?"cloth":i%2?"target":"proxy"},
                            {"id",!i?report.at("clothId"):list[(i-1)/2].at("id")},
                            {"lines",std::move(lines)}});
    }
    return {{"options",options},{"firstM",section.pair.first},{"secondM",section.pair.second},
            {"centerM",section.center},{"horizontal",section.horizontal},{"vertical",section.vertical},
            {"normal",section.normal},{"distanceMm",section.distanceMm},{"radiusMm",section.radiusMm},
            {"surfaces",std::move(surfaces)}};
}

void failure(const fs::path& input,const fs::path& stop,std::wstring_view action)
{
    auto check = [&] {
        if(!stop.empty() && fs::exists(stop)) throw Cancelled{};
    };
    check();
    const bool joint=input.filename()=="pair.json";
    require(joint || input.filename()=="job.json","Expected an unpublished job.json or pair.json");
    const bool withGap=action==L"contact-gap",withSection=action==L"contact-section";
    auto options=withGap || withSection ? contactRequest(withGap,joint) : Json(nullptr);
    check();
    emit({{"phase","verifying"}});
    std::optional<review::LayerReview> group;
    if(joint) group.emplace(input,check);
    const auto manifest=joint ? input.parent_path()/"simulation"/"job.json" : input;
    ReadGuard index(manifest);
    const auto folder=manifest.parent_path();
    ReadGuard state(folder/"status.json"), record(folder/"contact-failure.bin");
    ReadGuard fabric(folder/"input"/"samples.bin"), faces(folder/"input"/"triangles.bin");
    ReadGuard bodies(folder/"input"/"colliderTriangles.bin"), goals(folder/"input"/"motion.bin");
    const auto measured=readContactFailure(manifest,check);
    auto report=Json::parse(measured.report);
    check();
    Json final={{"phase","complete"},{"schemaVersion",1},{"recordSha256",measured.digest}};
    if(withSection || withGap)
    {
        for(const char* field:{"jobId","inputHash"})
            require(report.at(field)==options.at(field),"Diagnostic belongs to a different job");
        require(options.at("recordSha256")==measured.digest,"Diagnostic digest has changed");
    }
    if(group) final["layers"]=group->report(measured,report,options,check);
    if(withGap)
    {
        emit({{"phase","measuring"}});
        final["gap"]=gapReport(measured,report,options,check);
    }
    if(withSection)
    {
        emit({{"phase","sectioning"}});
        final["section"]=sectionReport(measured,report,options,check);
    }
    final["failure"]=std::move(report);
    check();
    emit(final);
}

void reviewMotion(const fs::path& manifest,const fs::path& stop)
{
    auto check = [&] {
        if(!stop.empty() && fs::exists(stop)) throw Cancelled{};
    };
    check();
    auto request = readRequest(check);
    const auto& r = request.range;
    emit({{"phase","verifying"}});
    ReadGuard index(manifest);
    require(index.manifestHash(check)==request.manifestHash,"Cache manifest has changed");
    ReadGuard data(manifest.parent_path()/"output"/"positions.bin");
    const auto source = loadResult(manifest,true,check);
    const auto& s = source.spec;
    require(s.clothId==request.clothId && source.outputHash==request.outputHash,
            "Cache identity differs from the requested output");
    auto last = Clock::now();
    auto progress = [&](int frame) {
        auto now = Clock::now();
        if(frame==r.start || frame==r.end || now-last>=std::chrono::milliseconds(120))
        {
            emit({{"phase","analyzing"},{"frame",frame},{"endFrame",r.end}});
            last = now;
        }
    };
    auto info = inspectHold(source,r,std::move(request.ids),check,progress);
    Json final = {{"phase","complete"},{"schemaVersion",1},{"manifestSha256",request.manifestHash},
                  {"clothId",s.clothId},{"jobId",s.jobId},{"topologyHash",source.topologyHash},
                  {"outputHash",source.outputHash},{"fps",s.fps},{"startFrame",r.start},
                  {"endFrame",r.end},{"intervals",r.intervals},{"stepP95Mm",r.stepP95Mm},
                  {"peakMm",r.peakMm},{"driftP95Mm",r.driftP95Mm},{"whole",report(info.whole,s.fps)},
                  {"selection",info.selection ? report(*info.selection,s.fps) : Json(nullptr)}};
    check();
    emit(final);
}
}

int wmain(int argc,wchar_t** argv)
{
    try
    {
        if(argc==2 && std::wstring_view(argv[1])==L"--version")
        {
            std::cout << "PyrrhaReviewWorker " << pyrrha::version() << std::endl;
            return 0;
        }
        if((argc==4 || argc==6) && (std::wstring_view(argv[1])==L"compare" ||
                                   std::wstring_view(argv[1])==L"grip" ||
                                   std::wstring_view(argv[1])==L"mesh" ||
                                   std::wstring_view(argv[1])==L"seam")
           && std::wstring_view(argv[2])==L"--input"
           && (argc==4 || (std::wstring_view(argv[4])==L"--cancel-file" && *argv[5])))
        {
            const fs::path stop = argc==4 ? L"" : argv[5];
            auto check = [&] {
                if(!stop.empty() && fs::exists(stop)) throw Cancelled{};
            };
            if(std::wstring_view(argv[1])!=L"compare")
            {
                check();
                emit({{"phase","verifying"}});
                // Many points and streams share the same cancellation marker.
                // Avoid a filesystem lookup at every sample and every block.
                auto next=Clock::now();
                auto poll=[&] {
                    const auto now=Clock::now();
                    if(now>=next)
                    {
                        check();
                        next=now+std::chrono::milliseconds(5);
                    }
                };
                Json report;
                if(std::wstring_view(argv[1])==L"grip") report=review::grip(argv[3],poll);
                else
                {
                    const auto doc=review::previewInput(poll);
                    if(std::wstring_view(argv[1])==L"seam") report=review::previewStitch(argv[3],doc,poll);
                    else
                    {
                        require(std::wstring_view(argv[3])==L"-","Expected scene snapshot on stdin");
                        report=review::previewMesh(doc,poll);
                    }
                }
                check();
                emit(report);
            }
            else review::compare(argv[3],check,emit);
            return 0;
        }
        if((argc==4 || argc==6) && (std::wstring_view(argv[1])==L"contact-failure"
                                    || std::wstring_view(argv[1])==L"contact-section"
                                    || std::wstring_view(argv[1])==L"contact-gap")
           && std::wstring_view(argv[2])==L"--input"
           && (argc==4 || (std::wstring_view(argv[4])==L"--cancel-file" && *argv[5])))
        {
            failure(argv[3],argc==4 ? L"" : argv[5],argv[1]);
            return 0;
        }
        require((argc==4 || argc==6) && std::wstring_view(argv[1])==L"motion"
                && std::wstring_view(argv[2])==L"--input"
                && (argc==4 || (std::wstring_view(argv[4])==L"--cancel-file" && *argv[5])),
                "Expected motion --input result.json [--cancel-file path] plus JSON on stdin");
        reviewMotion(argv[3],argc==4 ? L"" : argv[5]);
        return 0;
    }
    catch(const Cancelled&)
    {
        emit({{"phase","cancelled"}});
        return 2;
    }
    catch(const std::exception& e)
    {
        emit({{"phase","failed"},{"message",std::string(e.what()).substr(0,1024)}});
        return 1;
    }
}
