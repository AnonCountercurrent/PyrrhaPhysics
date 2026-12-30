#include <pyrrha/display_check.h>

#include <stdexcept>

using namespace pyrrha;

void require(bool ok)
{
    if(!ok) throw std::runtime_error("Display check differs from known surface.");
}

// A full mask exercises single-triangle queries against the entire tree.
// Compare them to the unordered traversal while refitting the same tree.
void checkPairTraversal()
{
    DisplayInspector inspector;
    inspector.beginSample({});
    Indices faces;
    Positions xyz;
    for(unsigned f=0; f<53; ++f)
    {
        const auto x = float((f*17)%7);
        const auto y = float((f*13)%5);
        xyz.insert(xyz.end(),{x,y,0, x+1,y,0, x,y+1,0});
        faces.insert(faces.end(),{3*f,3*f+1,3*f+2});
    }
    DisplayFaces every(faces.size()/3,true);
    for(int step=0; step<5; ++step)
    {
        auto all = inspector.inspect({xyz,faces},0,true);
        auto local = checkDisplay({xyz,faces},{},0,true,{},every);
        require(all.selfPairs && all.selfPairs==local.selfPairs && all.selfFaces==local.selfFaces);
        require(all.self.firstFace==local.self.firstFace && all.self.secondFace==local.self.secondFace);
        for(std::size_t f=0; f<every.size(); ++f)
            xyz[9*f+2] = float((f+step)%3)-1;
    }
}

int main()
{
    checkPairTraversal();
    Positions square{0,0,0, 1,0,0, 1,1,0, 0,1,0};
    Indices faces{0,1,2,0,2,3};
    Positions nearBy = square;
    for(std::size_t i = 2; i < nearBy.size(); i += 3) nearBy[i] = .125f;
    Positions bar{.6f,.1f,-1, .7f,.2f,1, .9f,.1f,1};
    Indices tri{0,1,2};
    auto test = checkDisplay({square,faces},{{nearBy,faces},{bar,tri},{bar,tri}},.25,true);
    require(test.objects.size()==3 && !test.selfPairs && test.obstacle==1);
    require(test.all.touching==1 && test.all.touchingPairs==2 && test.all.nearFaces==1);
    require(test.objects[0].nearFaces==2 && test.objects[0].nearPairs==4);
    require(test.all.closest.firstFace==0 && !test.all.closest.distance);
    auto equal = checkDisplay({square,faces},{{nearBy,faces}},.125,false);
    require(!equal.all.nearFaces && equal.all.closest.distance==.125);
    auto contact = checkDisplay({square,faces},{{square,faces}},0,false);
    require(contact.all.touching==2 && contact.all.touchingPairs==4);
    auto tilted = square;
    tilted[3] = -2;
    auto change = displayDeformation({tilted,faces},square);
    require(change.turns==1 && change.firstTurn==0 && change.maxStretch>3);
    auto still = displayDeformation({tilted,faces},square,{},&tilted);
    require(!still.turns && still.maxStretch==change.maxStretch && still.stretchFace==change.stretchFace);
    auto other = displayDeformation({tilted,faces},square,{false,true});
    require(!other.turns && other.stretchFace==1 && other.maxStretch==1.);
    auto local = checkDisplay({square,faces},{{bar,tri}},.01,false,{},{false,true});
    require(local.all.closest.firstFace==1 && !local.all.touching && local.all.closest.distance>0);
    for(auto bad : {DisplayFaces{false,false}, DisplayFaces{true}})
    {
        bool failed = false;
        try { checkDisplay({square,faces},{},0,true,{},bad); }
        catch(const std::invalid_argument&) { failed = true; }
        require(failed);
    }
    square.insert(square.end(),bar.begin(),bar.end());
    faces.insert(faces.end(),{4,5,6});
    auto self = checkDisplay({square,faces},{},0,true);
    require(self.selfPairs==1 && self.selfFaces==2 && self.self.firstFace==0 && self.self.secondFace==2);
    auto onBar = checkDisplay({square,faces},{},0,true,{},{false,false,true});
    require(onBar.selfPairs==1 && onBar.selfFaces==2 && onBar.self.firstFace==2 && onBar.self.secondFace==0);
    require(checkDisplay({square,faces},{},0,true,{},{true,false,true}).selfPairs==1);
    require(checkDisplay({square,faces},{},0,true,{},{false,true,false}).selfPairs==0);
    DisplayInspector inspector;
    inspector.beginSample({{nearBy,Indices{0,1,2,0,2,3}}});
    auto baseline = inspector.inspect({square,faces},.25,true);
    require(baseline.all.nearFaces==2 && baseline.all.touching==1 && baseline.selfPairs==1);
    auto raised = nearBy;
    for(std::size_t i=2; i<raised.size(); i+=3) raised[i] = 2.f;
    Indices flipped{0,1,3,1,2,3};
    inspector.beginSample({{raised,flipped}});
    auto clear = inspector.inspect({square,faces},.25,true);
    require(clear.all.closest.distance>=1 && !clear.all.nearFaces && clear.selfPairs==1);
    inspector.beginSample({{bar,tri}});
    auto moved = inspector.inspect({nearBy,flipped},.25,false);
    auto fresh = checkDisplay({nearBy,flipped},{{bar,tri}},.25,false);
    require(moved.all.closest.distance==fresh.all.closest.distance &&
            moved.all.closest.firstFace==fresh.all.closest.firstFace);
    bool cancelled = false;
    try { inspector.beginSample({{bar,tri}},[] { throw std::runtime_error("Stop"); }); }
    catch(const std::runtime_error&) { cancelled = true; }
    require(cancelled);
    cancelled = false;
    try { inspector.inspect({square,faces},.25,true); }
    catch(const std::logic_error&) { cancelled = true; }
    require(cancelled);
    inspector.beginSample({});
    bool detected = false;
    try { inspector.inspect({square,Indices{0,1,2,0,0,0}},0,false,{},{true,false}); }
    catch(const std::invalid_argument&) { detected = true; }
    require(detected);
    cancelled = false;
    try
    {
        checkDisplay({square,faces},{{bar,tri}},1,false,[] { throw std::runtime_error("Cancelled"); });
    }
    catch(const std::runtime_error&) { cancelled = true; }
    require(cancelled);
}
