#pragma once

#include "wrap_node.h"

namespace pyrrha::maya
{
struct WrapReview
{
    MString state = "unchecked";
    MString report = "{\"state\":\"unchecked\"}";
};

MObject reviewWrap(const MObject& node, MDataBlock& data, const MObject& raw,
                   const MMatrix& transform, const std::vector<double>& weights,
                   double strength, WrapReview& review);
void* wrapContactsCommand();
MSyntax wrapContactsSyntax();
}
