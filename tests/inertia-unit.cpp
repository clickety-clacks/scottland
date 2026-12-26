#include "inertia.hpp"
#include <cmath>
#include <cstdlib>
#include <iostream>
using scottland::windowing::inertial_axis;
int passed = 0;
void check(bool ok, const char *name)
{
    if (!ok) { std::cerr << "FAIL " << name << '\n'; std::exit(1); }
    ++passed;
}
bool near(double a, double b) { return std::abs(a-b) < 1e-8; }
int main()
{
    for (double dt : {0.001, 1.0/60, 0.04, 1.0})
    {
        for (double sign : {-1.0, 1.0})
        {
            inertial_axis axis; axis.impulse(sign * 335, 6000);
            double distance = 0;
            for (int n = 0; n < 1000 && axis.velocity != 0; ++n) distance += axis.step(dt, 608);
            check(near(distance, sign*335*335/(2.0*608)), "single impulse analytic distance at different frame rates");
            check(axis.velocity == 0, "stops without sign reversal");
        }
    }
    scottland::windowing::release_velocity release;
    for (uint32_t t : {0, 25, 50, 75}) release.add(UINT32_MAX - 50 + t, t * .4, 0);
    check(near(release.estimate(24).first, 400), "input timestamp wrap preserves velocity");
    std::cout << passed << " inertia unit checks passed\n";
}
