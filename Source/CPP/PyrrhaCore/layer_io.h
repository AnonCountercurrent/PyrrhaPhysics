#pragma once

#include <pyrrha/layers.h>
#include <nlohmann/json.hpp>

namespace pyrrha::layer_io
{
using Json = nlohmann::json;

struct Peer
{
    LayerVersion info;
    fs::path path;
    Json doc;
};

// Private bridge to the existing job codec. Only verified layer pairs and
// the producer checking both pending files may decode the embedded format.
Result decode(const fs::path& manifest, const Json& doc, bool full, const Checkpoint& cancel);
Json describe(const LayerPair& pair);
void attach(Json& doc, const LayerVersion& layer);
Peer verify(const fs::path& manifest, const Json& doc, const std::string& rawHash);
Json read(const fs::path& path, std::string* rawHash = nullptr);
void publish(const fs::path& path, const Json& doc, const Checkpoint& check = {});
std::string checksum(const Json& doc);
}
