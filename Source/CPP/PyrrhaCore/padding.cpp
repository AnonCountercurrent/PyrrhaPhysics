#include <pyrrha/material_raster.h>

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace pyrrha
{
namespace
{
using Index = std::uint32_t;
constexpr Index conflictBit = 1u<<31;
constexpr Index none = Texel::empty;

Index separation(Index a, Index b, Index width)
{
    int dx = int(a%width)-int(b%width);
    int dy = int(a/width)-int(b/width);
    return static_cast<Index>(dx*dx+dy*dy);
}
}

std::uint32_t MaterialRaster::donor(std::uint32_t i) const
{
    const auto v = donors.empty() ? none : donors.at(i);
    return v == none ? none : v & ~conflictBit;
}

bool MaterialRaster::contested(std::uint32_t i) const
{
    const auto v = donors.empty() ? none : donors.at(i);
    return v != none && (v & conflictBit) != 0;
}

void MaterialRaster::setPadding(unsigned radius, const Checkpoint& check)
{
    if(radius>64) throw std::invalid_argument("Expected a padding radius between 0 and 64 pixels");
    if(check) check();
    PaddingStats stats{radius};
    Indices next;
    if(radius && counts.covered && counts.covered<texels.size())
    {
        next.resize(texels.size(),none);
        auto island = [&](Index slot) {
            auto id=texels[slot].triangle;
            return id==none ? none : charts[material.cells()[id].receiver];
        };
        const int r = static_cast<int>(radius);
        int limit[65];
        for(int d=0; d<=r; ++d) limit[d]=int(std::sqrt(r*r-d*d));
        Index touched=0;
        // A nearest sample of any chart has a cardinal neighbour closer
        // to the hole, outside that chart. Interior samples cannot win.
        for(Index i=0; i<texels.size(); ++i)
        {
            if(check && i%65536==0) check();
            auto chart=island(i);
            if(chart==none) continue;
            int x=i%w,y=i/w;
            if((!x || island(i-1)==chart) && (x+1==int(w) || island(i+1)==chart) &&
               (!y || island(i-w)==chart) && (y+1==int(h) || island(i+w)==chart)) continue;
            if(check && ++touched%512==0) check();
            for(int row=std::max(0,y-r); row<=std::min(int(h)-1,y+r); ++row)
            {
                int span=limit[std::abs(y-row)];
                int end=std::min(int(w)-1,x+span);
                for(int col=std::max(0,x-span); col<=end; ++col)
                {
                    const Index k=row*w+col;
                    if(texels[k].valid()) continue;
                    auto& entry=next[k];
                    if(entry==none)
                    {
                        entry=i;
                        ++stats.filled;
                        continue;
                    }
                    Index previous=entry&~conflictBit;
                    if(!(entry&conflictBit) && island(previous)!=chart)
                    {
                        ++stats.contested;
                        entry|=conflictBit;
                    }
                    // Scan in increasing donor order. Equal distances keep
                    // the topmost then leftmost sample, even across islands.
                    if(separation(k,i,w)<separation(k,previous,w)) entry=(entry&conflictBit)|i;
                }
            }
        }
    }
    if(check) check();
    donors.swap(next);
    border.clear();
    paddingInfo=stats;
}
}
