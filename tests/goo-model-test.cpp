#include "../core/plugin/src/goo-model.hpp"
#include <cstdlib>
#include <iostream>
using namespace scottland::goo;
namespace
{
void require(bool condition, const char *message)
{
    if (!condition)
    {
        std::cerr << message << '\n';
        std::exit(1);
    }
}
}

int main()
{
    settings_t s;
    // The conservative radii must contain every potentially visible field sample,
    // including distant tails, many overlapping islands, deposits and custom curves.
    for (auto curve : {"", "0:1 .5:.8 1:.4", "0:1 .5:.25 1:0"})
    {
        require(s.curve(curve), "fixture curve rejected");
        s.noise = .9; s.wave_height = 2;
        std::vector<source_t> crowd;
        for (int k = 0; k < 12; k++)
        {
            source_t w;
            w.id = k; w.rect = {float(100 + k % 4 * 120), float(100 + k / 4 * 140), 45, 55};
            w.corners = {.7, .5, .8, .9}; w.dot = {w.rect.x, w.rect.y + 55, 1, 5};
            w.swell = 1; w.hinted = true; w.attention = k % 2;
            crowd.push_back(w);
        }
        auto radii = support_radii(crowd, s);
        amounts(crowd, s);
        bool saw_field = false, all_covered = true;
        for (int y = -500; y < 1000; y += 7)
            for (int x = -500; x < 1100; x += 7)
            {
                glm::vec2 p{float(x), float(y)};
                float f = density(p, crowd, s, .6, 1) * (1 + 3.9f * s.wave_height);
                if (f < s.threshold() * .97f) continue;
                saw_field = true;
                bool covered = false;
                for (size_t k = 0; k < crowd.size(); k++)
                {
                    auto q = glm::max(glm::abs(p - glm::vec2(crowd[k].rect)) -
                        glm::vec2(crowd[k].rect.z, crowd[k].rect.w), glm::vec2{0});
                    covered |= glm::length(q) <= radii[k] + .01f;
                }
                all_covered &= covered;
            }
        require(saw_field && all_covered, "expected a visible field within the support radii");
    }
}
