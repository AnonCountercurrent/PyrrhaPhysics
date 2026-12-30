#include "layer_request.h"
#include "layer_probe.h"

#include <windows.h>

#include <fstream>
#include <iomanip>
#include <sstream>

namespace pyrrha::layer_io
{
namespace
{
void require(bool condition, const std::string& reason)
{
    if (!condition) throw std::runtime_error(reason);
}

void identifier(const std::string& value)
{
    require(value.size() == 32 && value.find_first_not_of("0123456789abcdef") == std::string::npos,
            "Expected a 32-character layer directory identifier");
}
}

void checkRequestPath(const fs::path& file)
{
    const auto group = file.parent_path();
    const auto root = group.parent_path();
    require(file.filename() == "pair.json" && root.filename() == "pyrrha" &&
                root.parent_path().filename() == "cache" && file.lexically_normal() == file,
            "Expected cache/pyrrha/<group>/pair.json");
    identifier(group.filename().u8string());
    direct(root.parent_path(), true);
    direct(root, true);
    direct(group, true);
    direct(file, false);
}

void direct(const fs::path& path, bool directory)
{
    const auto attrs = GetFileAttributesW(path.c_str());
    require(attrs != INVALID_FILE_ATTRIBUTES && !(attrs & FILE_ATTRIBUTE_REPARSE_POINT) &&
                (directory ? fs::is_directory(path) : fs::is_regular_file(path)),
            "Missing or redirected layer path: " + path.filename().u8string());
}

Json request(const fs::path& path)
{
    direct(path, false);
    const auto length = fs::file_size(path);
    require(length > 0 && length <= 16384, "Unexpected layer request size");
    std::ifstream file(path, std::ios::binary);
    std::string bytes(static_cast<std::size_t>(length), '\0');
    file.read(bytes.data(), static_cast<std::streamsize>(length));
    require(file.good() && file.peek() == std::char_traits<char>::eof() && !file.bad(),
            "Incomplete layer request");
    unsigned keys = 0;
    auto doc = Json::parse(bytes, [&](int depth, Json::parse_event_t event, Json&) {
        require(depth <= 3, "Unexpected nesting in layer request");
        if (event == Json::parse_event_t::key) ++keys;
        return true;
    });
    const auto& members = doc.at("members");
    const bool probe = doc.contains("probe");
    if (probe) probeOptions(doc.at("probe"));
    require(keys == (probe ? 21 : 11) && doc.size() == (probe ? 4 : 3) &&
                doc.at("schemaVersion").is_number_unsigned() &&
                (doc.at("schemaVersion") == (probe ? 2 : 1) || doc.at("schemaVersion") == 3) &&
                doc.at("groupId") == path.parent_path().filename().u8string() && members.is_array() &&
                members.size() == 2,
            "Invalid layer request");
    for (const auto& member : members)
    {
        const auto id = member.at("jobId").get<std::string>();
        identifier(id);
        require(member.size() == 4 && member.at("clothId").is_string() && doc.at("groupId") != id,
                "Invalid layer member");
        for (auto name : {"inputHash", "topologyHash"})
        {
            auto hash = member.at(name).get<std::string>();
            require(hash.size() == 64 && hash.find_first_not_of("0123456789abcdef") == std::string::npos,
                    "Expected SHA-256 in layer request");
        }
    }
    require(members[0].at("jobId") != members[1].at("jobId") &&
                members[0].at("clothId") != members[1].at("clothId"),
            "Expected two distinct garments");
    return doc;
}

void validate(const LayerPair& pair, const Json& doc)
{
    require((doc.at("schemaVersion") == 3) == pair.simulation.spec.physics->secondMaterial.has_value(),
            "Layer request version does not match the captured materials or contacts");
    for (const auto& job : pair.inputs)
    {
        const auto& members = doc.at("members");
        const auto& declared = members[members[0].at("jobId") == job.spec.jobId ? 0 : 1];
        require(declared == Json{{"jobId", job.spec.jobId},
                                 {"clothId", job.spec.clothId},
                                 {"inputHash", job.inputHash},
                                 {"topologyHash", job.topologyHash}},
                "Changed layer capture: " + job.spec.jobId);
    }
}

std::string claim(const std::string& group)
{
    return "Joint simulation " + group;
}

Clearance rejectedGap(const LayerPair& pair, const ContactFailure& failure)
{
    // The solver rejected this step before a cache callback was made.
    const auto a = pair.extract(0, failure.fabric);
    const auto b = pair.extract(1, failure.fabric);
    return surfaceDistance({a, pair.inputs[0].triangles}, {b, pair.inputs[1].triangles});
}

std::string failureMessage(const LayerPair& pair, const ContactFailure& failure, const Clearance& gap,
                           const std::string& error)
{
    for (const auto& sample : failure.measurements)
    {
        if (!sample.failed()) continue;
        const auto describe = [&](std::size_t face) {
            auto where = pair.face(static_cast<std::uint32_t>(face));
            return pair.inputs.at(where.layer).spec.clothId + " face " + std::to_string(where.local);
        };
        std::ostringstream detail;
        detail << error << " Layer nearest to target: " << describe(sample.target.firstFace)
               << ", nearest to proxy: " << describe(sample.proxy.firstFace) << ". Layer gap "
               << std::setprecision(10) << gap.distance * 1000 << " mm, " << pair.inputs[0].spec.clothId
               << " face " << gap.firstFace << " / " << pair.inputs[1].spec.clothId << " face "
               << gap.secondFace;
        return detail.str();
    }
    throw std::invalid_argument("Missing failed layer contact");
}
}
