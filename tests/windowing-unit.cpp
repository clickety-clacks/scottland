#include "placement.hpp"
#include <algorithm>
#include <cmath>
#include <iostream>
#include <random>
using namespace scottland::windowing;
int passed = 0, failed = 0;
void check(bool ok, const char* name) { std::cout << (ok ? "PASS  " : "FAIL  ") << name << '\n';
    if (ok) ++passed; else ++failed; }
bool near(point a, point b, double epsilon = 1e-6) { return std::hypot(a.x - b.x, a.y - b.y) < epsilon; }
double overlap_score(point center, double width, double height, const std::vector<rectangle>& obstacles)
{
    double area = 0;
    for (const auto& obstacle : obstacles)
    {
        const double left = std::max(center.x - width / 2, obstacle.x);
        const double right = std::min(center.x + width / 2, obstacle.x + obstacle.width);
        const double top = std::max(center.y - height / 2, obstacle.y);
        const double bottom = std::min(center.y + height / 2, obstacle.y + obstacle.height);
        area += std::max(0.0, right - left) * std::max(0.0, bottom - top);
    }
    return area;
}
int main()
{
    rectangle region{0,0,500,400};
    std::vector<rectangle> obstacles{{100,50,200,200}};
    point memory{160,90};
    check(near(place_rectangle(100,80,region,obstacles, {400,300}, memory), memory), "occupied memory is authoritative");
    std::mt19937 rng(42); bool optimum = true;
    for (int trial = 0; trial < 100; ++trial)
    {
        std::vector<rectangle> others;
        for (int i = 0; i < 7; ++i) others.push_back({double(rng()%450),double(rng()%350),80,100});
        point pref{double(rng()%500),double(rng()%400)};
        auto actual = place_rectangle(80,60,region,others,pref,{},0);
        optimum &= actual.x >= 40 && actual.x <= 460 && actual.y >= 30 && actual.y <= 370;
        double placed_score = overlap_score(actual, 80, 60, others);
        for (int x = 40; x <= 460; x+=10) for (int y=30;y<=370;y+=10)
            optimum &= placed_score <= overlap_score({double(x), double(y)}, 80, 60, others) + 1e-6;
    }
    check(optimum,"100 randomized placements beat every point in a dense reference grid");
    std::cout<<passed<<" passed, "<<failed<<" failed\n";return failed?1:0;
}
