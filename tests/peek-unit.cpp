// Window avoidance, the peeking strip (WK13, P12, P13): the pure engine in core/plugin/src/peek.cpp.
#include "peek.hpp"
#include <algorithm>
#include <cmath>
#include <iostream>
#include <random>
#include <string>
using namespace scottland::windowing;
int passed = 0, failed = 0;
void check(bool ok, const std::string& name)
{
    std::cout << (ok ? "PASS  " : "FAIL  ") << name << '\n';
    if (ok) ++passed; else ++failed;
}
bool near(point a, point b, double e = 1e-6) { return std::hypot(a.x - b.x, a.y - b.y) < e; }
// Independent of the engine: does the window at offset o show a free w x h rectangle? A free
// rectangle can slide left and up until it touches an obstacle or a bound, so its corner can be
// taken from the bounds and the obstacles' far edges.
bool shows(rectangle frame, point o, double w, double h, rectangle screen, const std::vector<rectangle>& obstacles)
{
    double x1 = std::max(frame.x + o.x, screen.x), y1 = std::max(frame.y + o.y, screen.y);
    double x2 = std::min(frame.x + o.x + frame.width, screen.x + screen.width);
    double y2 = std::min(frame.y + o.y + frame.height, screen.y + screen.height);
    if (x2 - x1 < w - 1e-9 || y2 - y1 < h - 1e-9) return false;
    std::vector<double> xs{x1}, ys{y1};
    for (auto r : obstacles) { xs.push_back(r.x + r.width); ys.push_back(r.y + r.height); }
    for (double x : xs) for (double y : ys)
    {
        if (x < x1 - 1e-9 || y < y1 - 1e-9 || x + w > x2 + 1e-9 || y + h > y2 + 1e-9) continue;
        bool free = true;
        for (auto r : obstacles)
            if (x < r.x + r.width - 1e-9 && r.x < x + w - 1e-9 && y < r.y + r.height - 1e-9 && r.y < y + h - 1e-9)
            { free = false; break; }
        if (free) return true;
    }
    return false;
}
std::vector<peek_result> solve(const peek_request& request, size_t budget = SIZE_MAX)
{
    peek_pass pass(request);
    while (!peek_step(pass, budget)) {}
    return pass.results;
}
peek_window window(rectangle frame, double zone_x1 = -1e6, double zone_x2 = 1e6, bool anchored = false)
{
    peek_window w;
    w.frame = frame; w.zone_x1 = zone_x1; w.zone_x2 = zone_x2;
    w.center_y1 = -1e6; w.center_y2 = 1e6; w.anchored = anchored;
    w.full_hint = 72; w.minimum_hint = 48;
    return w;
}
int main()
{
    const rectangle screen{0, 0, 1000, 800};
    // Compare the solver with an independent search over integer offsets.
    {
        std::mt19937 rng(7);
        std::uniform_real_distribution<double> unit(0, 1);
        const rectangle small{0, 0, 160, 120};
        bool feasible = true, nearest = true, none_proven = true;
        size_t found = 0, none = 0;
        for (int trial = 0; trial < 150; ++trial)
        {
            auto ri = [&] (double lo, double hi) { return std::round(lo + unit(rng) * (hi - lo)); };
            rectangle frame{ri(10, 90), ri(10, 70), ri(20, 70), ri(20, 50)};
            std::vector<rectangle> obstacles;
            int k = int(ri(0, 12));
            for (int j = 0; j < k; ++j) obstacles.push_back({ri(-10, 150), ri(-10, 110), ri(5, 60), ri(5, 50)});
            // Include a fully covered screen so the no-solution oracle always runs.
            if (trial == 0) obstacles.push_back(small);
            double w = ri(4, 20), h = ri(4, 20);
            w = std::min(w, frame.width); h = std::min(h, frame.height);
            offset_box box{-ri(0, 40), ri(0, 40), -ri(0, 40), ri(0, 40)};
            double weights[4] = {1, 1, 1, 1};
            if (trial % 2) weights[int(ri(0, 3))] = 1, weights[(trial / 2) % 4] = 2;
            auto p = nearest_offset(frame, w, h, small, obstacles, {}, box, {}, weights);
            auto cost = [&] (point o) {
                return std::hypot(o.x * (o.x < 0 ? weights[0] : weights[1]), o.y * (o.y < 0 ? weights[2] : weights[3]));
            };
            if (p)
            {
                ++found;
                feasible &= shows(frame, p->offset, w, h, small, obstacles) &&
                    p->offset.x >= box.x1 - 1e-9 && p->offset.x <= box.x2 + 1e-9 &&
                    p->offset.y >= box.y1 - 1e-9 && p->offset.y <= box.y2 + 1e-9;
                feasible &= std::abs(cost(p->offset) - p->cost) < 1e-6;
            } else ++none;
            for (double x = box.x1; x <= box.x2; ++x) for (double y = box.y1; y <= box.y2; ++y)
            {
                if (p && cost({x, y}) >= p->cost - 1) continue;
                if (shows(frame, {x, y}, w, h, small, obstacles)) { if (p) nearest = false; else none_proven = false; }
            }
        }
        check(found && feasible, "every returned offset is feasible, inside its limits, at its cost");
        check(nearest, "no integer offset is more than 1 px nearer than the returned one (" +
            std::to_string(found) + " found)");
        check(none && none_proven, "'no offset' is true: the brute force finds none either (" + std::to_string(none) + " cases)");
    }
    {
        // Property: random stacks never put a center outside its zone.
        std::mt19937 rng(11);
        std::uniform_real_distribution<double> x(0, 900), y(0, 700), s(100, 500);
        const double zones[3][2] = {{20, 350}, {350, 650}, {650, 980}};
        bool inside = true, anchored_still = true;
        for (int trial = 0; trial < 32; ++trial)
        {
            peek_request q; q.screen = screen; q.window_mode = trial % 2;
            for (int i = 0; i < 8; ++i)
            {
                rectangle f{x(rng), y(rng), s(rng), s(rng) * .7};
                double c = f.x + f.width / 2;
                int z = c < 350 ? 0 : c < 650 ? 1 : 2;
                auto w = window(f, zones[z][0], zones[z][1], i == 3);
                w.center_y1 = 0; w.center_y2 = 800;
                q.windows.push_back(w);
            }
            auto out = solve(q);
            inside &= out.size() == q.windows.size();
            for (size_t i = 0; i < std::min(out.size(), q.windows.size()); ++i)
            {
                const auto& w = q.windows[i];
                double c = w.frame.x + w.frame.width / 2 + out[i].target.x;
                double cy = w.frame.y + w.frame.height / 2 + out[i].target.y;
                // The true position is always allowed (where the user put it), even off limits.
                double tx = w.frame.x + w.frame.width / 2, ty = w.frame.y + w.frame.height / 2;
                inside &= c >= std::min(tx, w.zone_x1) - 1e-6 && c <= std::max(tx, w.zone_x2) + 1e-6 &&
                    cy >= std::min(ty, 0.0) - 1e-6 && cy <= std::max(ty, 800.0) + 1e-6;
                if (w.anchored) anchored_still &= near(out[i].target, {});
            }
        }
        check(inside, "no displayed center ever leaves its zone or the screen (P13)");
        check(anchored_still, "an anchored window never moves");
    }
    std::cout << passed << " passed, " << failed << " failed\n";
    return failed ? 1 : 0;
}
