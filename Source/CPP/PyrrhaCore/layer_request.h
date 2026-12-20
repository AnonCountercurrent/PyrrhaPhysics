#pragma once

#include "layer_io.h"
#include <pyrrha/contact_failure.h>

namespace pyrrha::layer_io
{
// Both the producer and the offline reviewer must accept exactly the same pair.
void direct(const fs::path& path, bool directory);
void checkRequestPath(const fs::path& file);
Json request(const fs::path& path);
void validate(const LayerPair& pair, const Json& doc);
std::string claim(const std::string& group);
Clearance rejectedGap(const LayerPair& pair, const ContactFailure& failure);
std::string failureMessage(const LayerPair& pair, const ContactFailure& failure, const Clearance& gap,
                           const std::string& error);
}
