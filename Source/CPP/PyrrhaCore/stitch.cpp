#include <pyrrha/job.h>

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace pyrrha
{
namespace
{
void require(bool ok, const char* message)
{
    if(!ok) throw std::invalid_argument(message);
}

void checkLayout(const Stitch& s)
{
    require(!s.a.empty() && !s.b.empty() && s.a.size() <= 250000 && s.b.size() <= 250000,
            "Invalid stitch side length");
    if(s.arcA.empty() && s.arcB.empty())
    {
        require(s.a.size() == s.b.size(), "Expected matching stitch sides");
        return;
    }
    const auto valid = [](const Indices& arc, const Indices& vertices) {
        return arc.size() >= 2 && arc.size() == vertices.size() && arc.front() == 0 &&
               arc.back() == Stitch::arcScale &&
               std::adjacent_find(arc.begin(), arc.end(), std::greater_equal<>()) == arc.end();
    };
    require(valid(s.arcA, s.a) && valid(s.arcB, s.b), "Stitch arc lengths must increase along each side");
}
}

void Stitch::validate(std::uint32_t vertices) const
{
    constexpr auto allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-";
    require(!id.empty() && id.size() <= 128 && id.find_first_not_of(allowed) == std::string::npos
            && peer.size() <= 128 && peer.find_first_not_of(allowed) == std::string::npos,
            "Invalid stitch identity");
    checkLayout(*this);
    require(stiffness > 0 && stiffness <= 1e6 && gap >= 0 && gap <= 1000, "Invalid stitch stiffness or gap");
    require(delayFrames >= 0 && delayFrames <= 1000000 && closeFrames >= 0 && closeFrames <= 1000000 &&
            zipFrames >= -1000000 && zipFrames <= 1000000 && holdFrames >= 0 && holdFrames <= 1000000,
            "Invalid stitch timing");
    auto distinct = [](Indices ids, std::uint32_t count) {
        std::sort(ids.begin(), ids.end());
        require(ids.back() < count && std::adjacent_find(ids.begin(), ids.end()) == ids.end(),
                "Stitch vertices must be distinct and in bounds");
    };
    if(peer.empty())
    {
        auto ids = a;
        ids.insert(ids.end(), b.begin(), b.end());
        distinct(std::move(ids), vertices);
    }
    else
    {
        distinct(a, vertices);
        distinct(b, 10000000); // peer's local side verifies the actual bound
    }
}

int Stitch::release() const
{
    return holdFrames ? delayFrames + closeFrames + (a.size() > 1 ? std::abs(zipFrames) : 0) + holdFrames : 0;
}

std::vector<StitchLink> Stitch::links(std::vector<double>* progress) const
{
    checkLayout(*this);
    std::vector<StitchLink> result;
    result.reserve(arcA.empty() ? a.size() : a.size() + b.size() - 2);
    if(progress) progress->clear();
    auto start = [&](double u) {
        if(progress) progress->push_back(u);
        if(a.size() < 2) return double(delayFrames);
        return delayFrames + (zipFrames < 0 ? u - 1 : u) * zipFrames;
    };
    if(arcA.empty())
    {
        for(std::size_t i = 0; i < a.size(); ++i)
            result.push_back({a[i], b[i], b[i], 0, start(a.size() > 1 ? double(i)/(a.size()-1) : 0), false});
        return result;
    }

    // Merge normalized arc coordinates. Every vertex contributes once.
    // At a shared knot emit only one thread. Otherwise the opposite point
    // moves with the edge, with no additional mass or resampling per frame.
    auto edge = [&](std::uint32_t point, std::uint32_t u, const Indices& ids, const Indices& arc,
                    std::size_t next, bool fromB) {
        const double mix = double(u - arc[next-1]) / (arc[next] - arc[next-1]);
        result.push_back({point, ids[next-1], ids[next], mix, start(double(u)/arcScale), fromB});
    };
    std::size_t i = 0, j = 0;
    while(i < a.size() && j < b.size())
    {
        const auto p = arcA[i], q = arcB[j];
        // Float mesh coordinates can split a common interior knot by a
        // few parts in 10^8. Never collapse a neighboring interval.
        if(p == q || (std::max(p,q) - std::min(p,q) <= 100 && i+1 < a.size() && j+1 < b.size()
                      && arcA[i+1] > q && arcB[j+1] > p))
        {
            result.push_back({a[i], b[j], b[j], 0, start(0.5*(p+q)/arcScale), false});
            ++i;
            ++j;
        }
        else if(p < q)
        {
            edge(a[i], p, b, arcB, j, false);
            ++i;
        }
        else
        {
            edge(b[j], q, a, arcA, i, true);
            ++j;
        }
    }
    return result;
}
}
