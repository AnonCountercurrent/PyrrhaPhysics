#include <pyrrha/grip_contact.h>

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>

using namespace pyrrha;

static void check(bool ok)
{
    if(!ok) throw std::runtime_error("Grip contact mismatch");
}

static bool near(double a, double b)
{
    return std::abs(a-b) < 1.e-8;
}

int main()
{
    const Positions cloth{0,0,0, 1,0,0, 0,1,0, 1,1,0};
    const Indices triangles{0,1,2, 2,1,3};
    const ContactFrame body{{0,0,-.5f, 1,0,-.5f, 0,1,-.5f},
                            {0,0,.25f, 1,0,.25f, 0,1,.25f}};
    const Indices face{0,1,2};
    const std::vector<double> paint{.9,.5,.1,.5};
    const auto trial = [&](const Indices& fixed, int side, bool keep) {
        return gripContact({cloth,triangles},fixed,paint,body,face,.125,.125,side,keep);
    };
    auto a = trial({},1,false);
    check(a.samples.size()==4 && a.selected==3 && near(a.original,2) && near(a.retained,1.5));
    check(a.weights==std::vector<double>({.9,.5,.1,0}));
    check(a.samples[0].target.side==-1 && a.samples[0].proxy.side==1);
    check(near(a.samples[0].target.margin,.375) && near(a.samples[0].proxy.margin,.125));
    check(!a.samples[3].selected && near(a.samples[3].proxy.margin,.625));
    check(trial({},-1,true).weights.empty());
    auto b = trial({},0,true);
    check(b.weights[0]==1 && near(b.weights[1],5./6) && near(b.weights[2],1./6) && !b.weights[3]);
    auto f = trial({0},1,true);
    check(f.samples.size()==3 && f.weights[0]==paint[0] && near(f.original,1.1));
    check(near(f.weights[1]+f.weights[2],1.1));
    auto none = trial({0,1,2,3},0,false);
    check(none.samples.empty() && none.weights.empty());
    auto impossible = gripContact({cloth,triangles},{},{1,1,1,.1},body,face,.1,.2,0,true);
    check(impossible.selected==3 && impossible.weights.empty());
    // Direct addition can round 0.8 + 0.8 + 0.8 + 0.6 above capacity.
    const auto full = gripContact({cloth,triangles},{},{.8,.8,.8,.6},body,face,.1,.2,0,true);
    check(full.weights==std::vector<double>({1,1,1,0}));
    const auto over = gripContact({cloth,triangles},{},{.8,.8,.8,.6000000001},body,face,.1,.2,0,true);
    check(over.weights.empty());
    const Indices flipped{0,2,1, 1,2,3};
    auto reverse = gripContact({cloth,flipped},{},paint,body,face,.125,.125,-1,false);
    check(reverse.weights==a.weights && reverse.samples[1].proxy.side==-1);
    // Equidistant sheets and grazing projections must not choose a side.
    Positions equal = body.observed;
    for(unsigned i=0; i<9; ++i) equal.push_back(i%3==2 ? -.25f : body.observed[i]);
    auto two = gripContact({cloth,triangles},{},paint,{equal,equal},{0,1,2,3,4,5},0.,.5,1,false);
    check(two.samples[0].proxy.side==0 && two.samples[0].proxy.face==0 && two.weights.empty());
    Positions plane{-2,-2,0, 2,-2,0, 0,2,0};
    auto flat = gripContact({cloth,triangles},{},paint,{plane,plane},face,.1,.01,0,false);
    check(flat.samples[0].proxy.side==0 && near(flat.samples[0].proxy.margin,-.1));
    plane[2]=plane[5]=plane[8]=.25f;
    auto pose = gripContact({cloth,triangles},{},paint,{plane,plane},face,0,.25,1,false);
    check(pose.samples[0].selected && near(pose.samples[0].proxy.margin,.25));

    for(unsigned i=0;i<4;++i)
    {
        try
        {
            auto bad = paint;
            if(i==0) bad[1] = std::numeric_limits<double>::quiet_NaN();
            if(i==1) bad.pop_back();
            gripContact({cloth,triangles},{},bad,body,face,0,i==2 ? -1. : .25,i==3 ? 3 : 0,false);
        }
        catch(const std::invalid_argument&) { continue; }
        throw std::runtime_error("Invalid contact request accepted");
    }
}
