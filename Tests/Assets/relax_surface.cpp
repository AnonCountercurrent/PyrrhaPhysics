// Accelerate the dense garment generator. This acts on the design surface
// before binding. It is neither a simulation pass nor a cache filter.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

namespace
{
struct Point
{
    double x,y,z;
    Point operator+(Point a) const { return {x+a.x,y+a.y,z+a.z}; }
    Point operator-(Point a) const { return {x-a.x,y-a.y,z-a.z}; }
    Point operator*(double s) const { return {x*s,y*s,z*s}; }
    Point& operator+=(Point a) { return *this = *this+a; }
    Point& operator-=(Point a) { return *this = *this-a; }
};

struct Face { std::uint32_t a,b,c; };

double dot(Point a, Point b) { return a.x*b.x+a.y*b.y+a.z*b.z; }
double length(Point a) { return std::sqrt(dot(a,a)); }

Point cross(Point a, Point b)
{
    return {a.y*b.z-b.y*a.z, a.z*b.x-b.z*a.x, a.x*b.y-b.x*a.y};
}

template<class T>
std::vector<T> read(std::size_t count)
{
    std::vector<T> out(count);
    if(!std::cin.read(reinterpret_cast<char*>(out.data()),sizeof(T)*count))
        throw std::invalid_argument("Incomplete surface");
    return out;
}

struct Surface
{
    std::vector<Point> positions;
    std::vector<Face> faces;
    std::vector<unsigned char> rim;

    void normals(std::vector<Point>& n) const
    {
        n.assign(positions.size(),{});
        for(auto [a,b,c] : faces)
        {
            const Point m = cross(positions[b]-positions[a],positions[c]-positions[a]);
            n[a]+=m;
            n[b]+=m;
            n[c]+=m;
        }
        for(std::size_t i=0; i<n.size(); ++i)
        {
            if(rim[i]) n[i].y = 0;
            n[i] = n[i]*(1.0/std::max(1e-12,length(n[i])));
        }
    }

    void corrections(std::vector<Point>& delta, double target, double weight) const
    {
        delta.assign(positions.size(),{});
        for(auto [a,b,c] : faces)
        {
            const Point ab=positions[b]-positions[a], ac=positions[c]-positions[a];
            const Point bc=positions[c]-positions[b], m=cross(ab,ac);
            const double aa=dot(bc,bc), bb=dot(ac,ac), cc=dot(ab,ab), area2=dot(m,m);
            if(!std::isfinite(area2) || area2<=1e-24)
                throw std::invalid_argument("Degenerate surface during relaxation");
            if(area2 >= target*target*std::max({aa,bb,cc})) continue;
            const double twiceArea = std::sqrt(area2);

            // Differentiate each deficient altitude with respect to all
            // three corners, including motion of its opposite edge.
            auto push = [&](auto i, auto j, auto k, Point ij, Point jk, double edge2) {
                if(area2 >= target*target*edge2) return;
                const double gap = target*(std::sqrt(edge2)/twiceArea)-1.;
                const double t = -dot(ij,jk)/edge2;
                const Point g = (ij+jk*t)*(-gap*(1.+weight*gap));
                delta[i]+=g;
                delta[j]-=g*(1.-t);
                delta[k]-=g*t;
            };
            push(a,b,c,ab,bc,aa);
            push(b,c,a,bc,ac*(-1.),bb);
            push(c,a,b,ac*(-1.),ab,cc);
        }
    }

    void relax(int steps, double target, double weight, double rate, double damping, double limit)
    {
        std::vector<Point> n,delta,velocity(positions.size());
        for(int step=0; step<steps; ++step)
        {
            if(step%20==0) normals(n);
            corrections(delta,target,weight);
            const double decay = step>steps-8 ? .62 : damping;
            for(std::size_t i=0; i<positions.size(); ++i)
            {
                Point d = delta[i]*rate + velocity[i]*decay;
                if(rim[i]) d.y = 0;
                d-=n[i]*dot(d,n[i]);
                const double size = length(d);
                if(size>limit) d=d*(limit/size);
                velocity[i]=d;
                positions[i]+=d;
            }
        }
    }
};

int number(const char* value, int upper)
{
    std::size_t end = 0;
    int result = std::stoi(value,&end);
    if(value[end] || result<1 || result>upper) throw std::invalid_argument("Invalid count");
    return result;
}

double parameter(const char* value, double lower, double upper)
{
    std::size_t end = 0;
    double result = std::stod(value,&end);
    if(value[end] || !(result>=lower && result<=upper))
        throw std::invalid_argument("Invalid relaxation parameter");
    return result;
}
}

int main(int argc, char** argv)
{
    static_assert(sizeof(Point)==24 && sizeof(Face)==12);
    try
    {
        if(argc!=9)
            throw std::invalid_argument("Usage: PyrrhaKnitRelax vertices faces steps target weight rate damping limit");
#ifdef _WIN32
        if(_setmode(_fileno(stdin),_O_BINARY)==-1 || _setmode(_fileno(stdout),_O_BINARY)==-1)
            throw std::runtime_error("Cannot select binary mode");
#endif
        const int vertices = number(argv[1],2000000), count = number(argv[2],4000000);
        Surface surface{read<Point>(vertices),read<Face>(count),read<unsigned char>(vertices)};
        if(std::cin.peek()!=std::char_traits<char>::eof())
            throw std::invalid_argument("Unexpected data after rim flags");
        for(auto p : surface.positions)
            if(!std::isfinite(dot(p,p))) throw std::invalid_argument("Invalid coordinates");
        for(auto [a,b,c] : surface.faces)
            if(std::max({a,b,c})>=surface.positions.size())
                throw std::invalid_argument("Face outside surface");
        surface.relax(number(argv[3],5000),parameter(argv[4],1e-5,100.),parameter(argv[5],0.,10.),
                      parameter(argv[6],1e-6,.5),parameter(argv[7],0.,1.),parameter(argv[8],1e-6,1.));
        std::cout.write(reinterpret_cast<const char*>(surface.positions.data()),sizeof(Point)*vertices);
        return std::cout.good() ? 0 : 1;
    }
    catch(const std::exception& e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
