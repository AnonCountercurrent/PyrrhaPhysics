#include "preview.h"
#include "read_guard.h"

#include <cmath>
#include <iostream>
#include <set>

namespace pyrrha::review
{
Json previewInput(const Checkpoint& check)
{
    std::string text;
    std::array<char,65536> block;
    while(std::cin.read(block.data(),block.size()) || std::cin.gcount())
    {
        check();
        text.append(block.data(),static_cast<std::size_t>(std::cin.gcount()));
        require(text.size()<=(96ull<<20),"Oversize preview input");
    }
    std::array<std::set<std::string>,10> keys;
    std::size_t events=0;
    auto doc=Json::parse(text,[&](int depth,Json::parse_event_t event,Json& value) {
        if(!(events++ % 16384)) check();
        require(depth>=0 && depth<9,"Oversize preview structure");
        if(event==Json::parse_event_t::object_start) keys[depth+1].clear();
        if(event==Json::parse_event_t::key)
            require(keys[depth].insert(value.get<std::string>()).second,"Repeated preview field");
        return true;
    });
    check();
    require(doc.is_object() && index(doc.at("schemaVersion"))==1,"Unexpected preview schema");
    return doc;
}

std::uint32_t index(const Json& x)
{
    require(x.is_number_integer() && x>=0 && x<=100000000,"Invalid preview index");
    return x.get<std::uint32_t>();
}

Indices indices(const Json& values)
{
    require(values.is_array(),"Expected preview indices");
    Indices result;
    result.reserve(values.size());
    for(const auto& x:values) result.push_back(index(x));
    return result;
}

double number(const Json& x)
{
    require(x.is_number() && std::isfinite(x.get<double>()),"Expected a finite preview number");
    return x.get<double>();
}

RefinementMesh meshInput(const Json& data)
{
    RefinementMesh m;
    const auto& positions=data.at("positions");
    require(positions.is_array() && positions.size()<=1500000 && data.at("triangles").size()<=3000000,
            "Mesh too large for preview");
    m.positions.reserve(positions.size());
    for(const auto& x:positions)
    {
        const auto value=static_cast<float>(number(x));
        require(std::isfinite(value),"Invalid preview position");
        m.positions.push_back(value);
    }
    m.triangles=indices(data.at("triangles"));
    m.uvCorners=indices(data.at("uvCorners"));
    m.uvCount=index(data.at("uvCount"));
    m.thickness=number(data.at("thickness"));
    m.selfContact=data.at("selfContact").get<bool>();
    return m;
}
}
