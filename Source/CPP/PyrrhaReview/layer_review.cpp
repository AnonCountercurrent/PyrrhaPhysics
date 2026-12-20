#include "layer_review.h"
#include "contact_io.h"

namespace pyrrha::review
{
using layer_io::Json;

void LayerReview::capture(const fs::path& folder, const std::string& claimHash, const Checkpoint& check)
{
    guards.emplace_back(folder, true);
    guards.emplace_back(folder / "job.json");
    guards.emplace_back(folder / "input", true);
    // The solver reserves all three directories with an exclusive claim.
    // This binds identical repeated submissions to the right group.
    guards.emplace_back(folder / "worker.log");
    require(guards.back().manifestHash(check) == claimHash, "Joint capture belongs to a different group");
    unsigned count = 0;
    for (const auto& entry : fs::directory_iterator(folder / "input"))
    {
        check();
        require(++count <= 16, "Unexpected layer streams");
        guards.emplace_back(entry.path());
    }
}

void LayerReview::unpublished() const
{
    for (const auto& file : {"mapping.json", "complete.json", "cancel.request", "result.json"})
        require(!fs::exists(group / file), "Expected an unpublished layer failure");
    auto clean = [](const fs::path& path) {
        require(!fs::exists(path / "result.json") && !fs::exists(path / "cancel.request"),
                "Unexpected published or cancelled layer");
    };
    clean(group / "simulation");
    for (const auto& member : pair.inputs)
        clean(member.directory);
}

LayerReview::LayerReview(const fs::path& file, const Checkpoint& check) : group(file.parent_path())
{
    layer_io::checkRequestPath(file);
    const auto root = group.parent_path();
    for (const auto& path : {root.parent_path(), root, group})
        guards.emplace_back(path, true);
    guards.emplace_back(file);
    requestHash = guards.back().manifestHash(check);
    guards.emplace_back(group / "status.json");
    const auto doc = layer_io::request(file);
    const auto claim = layer_io::claim(doc.at("groupId").get<std::string>()) + "\r\n";
    Digest digest;
    digest.update(claim.data(), claim.size());
    const auto expected = digest.finish();
    const auto simulation = group / "simulation";
    capture(simulation, expected, check);
    guards.emplace_back(simulation / "status.json");
    guards.emplace_back(simulation / "contact-failure.bin");
    std::array<fs::path, 2> inputs;
    for (unsigned i = 0; i < inputs.size(); ++i)
    {
        auto member = root / doc.at("members").at(i).at("jobId").get<std::string>();
        capture(member, expected, check);
        inputs[i] = member / "job.json";
    }
    pair = verifyLayers(inputs, simulation, check);
    layer_io::validate(pair, doc);
    unpublished();
}

Json LayerReview::report(const ContactFailure& failure, const Json& record, const Json& options,
                         const Checkpoint& check) const
{
    const auto& job = pair.simulation;
    require(record.at("inputHash") == job.inputHash && record.at("topologyHash") == job.topologyHash &&
                record.at("clothId") == job.spec.clothId && record.at("jobId") == job.spec.jobId,
            "Unexpected layer contact identity");
    auto result = layer_io::describe(pair);
    if (!options.is_null())
        require(options.at("groupId") == result.at("groupId") && options.at("requestSha256") == requestHash,
                "The requested layer group changed");
    check();
    auto gap = layer_io::rejectedGap(pair, failure);
    const auto message =
        layer_io::failureMessage(pair, failure, gap, record.at("message").get<std::string>());
    verifyContactStatus(group, job.spec, record.at("step").get<std::uint32_t>(), message);
    const auto& failed = failure.measurements.at(record.at("failedIndex").get<std::size_t>());
    auto address = [&](const Clearance& nearPair) {
        const auto where = pair.face(static_cast<std::uint32_t>(nearPair.firstFace));
        return Json{{"member", where.layer}, {"face", where.local}};
    };
    result["requestSha256"] = requestHash;
    result["target"] = address(failed.target);
    result["proxy"] = address(failed.proxy);
    result["gap"] = {
        {"mm", gap.distance * 1000}, {"firstFace", gap.firstFace}, {"secondFace", gap.secondFace}};
    unpublished();
    return result;
}
}
