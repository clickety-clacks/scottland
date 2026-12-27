// Spread and Gather geometry, admission, and cancellation without a compositor.
#include "spread-job.hpp"
#include "spread.hpp"
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <fstream>
#include <map>
#include <memory>
#include <random>
#include <set>
#include <string>
#include <vector>

using namespace scottland::spread;

static int failures = 0, checks = 0, hanging = 0;
#define CHECK(cond, ...) do { ++checks; if (!(cond)) { ++failures; std::printf("FAIL %s:%d: %s ", __FILE__, __LINE__, #cond); \
    std::printf(__VA_ARGS__); std::printf("\n"); } } while (0)

// The plugin's place() with no custom curve (scottland.cpp), for a screen width.
struct zones_t
{
    double W = 2560, center_pct = 33.333, rail_pct = 2, min_scale = 0.2, max_scale = 1, blend = 40;

    double curve(double t) const
    {
        return max_scale - t * (max_scale - min_scale);
    }

    double scale(double x) const
    {
        double center_half = W * center_pct / 200, rail = W * rail_pct / 100;
        double from_middle = std::abs(x - W / 2), to_rail = W / 2 - rail;
        if (from_middle <= center_half) return 1;
        if (from_middle >= to_rail) return min_scale;
        double span = std::max(1.0, to_rail - center_half);
        double b = std::clamp(blend, 0.0, span * 0.5);
        double into = from_middle - center_half;
        if (into < b)
        {
            double u = into / b, p1 = curve(0), m1 = (min_scale - max_scale) * b / (span - b);
            double u2 = u * u, u3 = u2 * u;
            double s = (2 * u3 - 3 * u2 + 1) + (-2 * u3 + 3 * u2) * p1 + (u3 - u2) * m1;
            return std::clamp(s, 0.05, 1.0);
        }
        return curve((into - b) / std::max(1.0, span - b));
    }
};

static snapshot_t screen(double W, double H, zones_t z = {}, double bar = 0)
{
    z.W = W;
    snapshot_t s;
    s.screen_width = W; s.screen_height = H;
    s.workarea = {0, bar, W, H};
    s.padding = 16;
    s.center_half = W * z.center_pct / 200;
    s.rail_width = W * z.rail_pct / 100;
    s.scale = [z] (double x) { return z.scale(x); };
    // WP4: the first center whose scale reads as scaled (zone_spot's search).
    double inner = W / 2 - s.center_half - 1, outer = s.rail_width + 1;
    double outer_scale = z.scale(outer);
    double threshold = 1 - std::min(0.05, std::max(0.0, (1 - outer_scale) / 2));
    for (int step = 1; step <= 128; ++step)
    {
        double trial = inner + (outer - inner) * step / 128;
        if (z.scale(trial) > threshold) continue;
        s.arrival_inset = (W / 2 - trial) - s.center_half;
        break;
    }
    return s;
}

static void set_solo(snapshot_t& s, double w, double h, double cx, double cy)
{
    s.solo = {cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2};
}

static window_t window(uint64_t id, role_t role, double w, double h, double cx, double cy, double scale = 1,
    bool pinned = false, uint32_t recency = 0)
{
    window_t win;
    win.id = id; win.role = role; win.width = w; win.height = h;
    win.cx = representable(cx, w); win.cy = representable(cy, h);
    win.scale = scale; win.pinned = pinned; win.recency = recency;
    return win;
}

static void add_resident(snapshot_t& s, uint64_t id, double w, double h, double cx, double cy)
{
    double x = representable(cx, w);
    s.windows.push_back(window(id, role_t::resident, w, h, x, cy, std::clamp(s.scale(x), 0.05, 1.0)));
}

struct final_t { double cx, cy, s; bool moved; };

static std::map<uint64_t, final_t> final_layout(const snapshot_t& s, const result_t& r)
{
    std::map<uint64_t, final_t> out;
    for (const auto& w : s.windows) out[w.id] = {w.cx, w.cy, w.scale, false};
    for (const auto& m : r.moves) out[m.id] = {m.cx, m.cy, m.scale, true};
    return out;
}

static box rect_of(const window_t& w, const final_t& f)
{
    return {f.cx - w.width * f.s / 2, f.cy - w.height * f.s / 2, f.cx + w.width * f.s / 2, f.cy + w.height * f.s / 2};
}

static bool conflicts(const box& a, const box& b, double gap)
{
    return std::min(a.x1, b.x1) - std::max(a.x0, b.x0) + gap > 1e-7 &&
        std::min(a.y1, b.y1) - std::max(a.y0, b.y0) + gap > 1e-7;
}

// The invariants of final.md section 6 that can be read from a snapshot and its result.
static void check_invariants(const snapshot_t& s, const result_t& r, const char *name)
{
    double mid = s.screen_width / 2;
    auto layout = final_layout(s, r);
    std::map<uint64_t, const window_t*> by_id;
    for (const auto& w : s.windows) by_id[w.id] = &w;
    bool unchanged = r.status == status_t::unchanged_budget || r.status == status_t::unchanged_exhausted ||
        r.status == status_t::unavailable;
    if (unchanged) { CHECK(r.moves.empty(), "%s: unchanged result has moves", name); return; }
    std::set<uint64_t> moved;
    for (const auto& m : r.moves)
    {
        CHECK(by_id.count(m.id), "%s: move of unknown window %llu", name, (unsigned long long)m.id);
        if (!by_id.count(m.id)) continue;
        const auto& w = *by_id[m.id];
        moved.insert(m.id);
        CHECK(w.role != role_t::fixed, "%s: fixed window %llu moved", name, (unsigned long long)w.id);
        // Representable: integer top-left.
        CHECK(std::abs((m.cx - w.width / 2) - std::round(m.cx - w.width / 2)) < 1e-6 &&
            std::abs((m.cy - w.height / 2) - std::round(m.cy - w.height / 2)) < 1e-6,
            "%s: %llu not representable", name, (unsigned long long)w.id);
        // Periphery only: never a rail, never the center zone (P13), never off screen (WP7).
        double fm = std::abs(m.cx - mid);
        CHECK(fm > s.center_half && fm < mid - s.rail_width, "%s: %llu center %.1f not in the periphery", name,
            (unsigned long long)w.id, m.cx);
        box b = rect_of(w, {m.cx, m.cy, m.scale, true});
        CHECK(b.x0 >= s.workarea.x0 - 1e-6 && b.x1 <= s.workarea.x1 + 1e-6 && b.y0 >= s.workarea.y0 - 1e-6 &&
            b.y1 <= s.workarea.y1 + 1e-6, "%s: %llu off the workarea", name, (unsigned long long)w.id);
        if (w.role == role_t::resident)
        {
            // P1: same side; never larger; never inward of where the user put it.
            CHECK((m.cx < mid) == (w.cx < mid), "%s: resident %llu changed side", name, (unsigned long long)w.id);
            CHECK(m.scale <= w.scale + 1e-9, "%s: resident %llu grew %.4f -> %.4f", name, (unsigned long long)w.id,
                w.scale, m.scale);
            CHECK(std::abs(m.cx - mid) >= std::abs(w.cx - mid) - 1e-6, "%s: resident %llu moved inward", name,
                (unsigned long long)w.id);
            CHECK(!m.pin || (std::abs(m.cx - w.cx) < 1e-6 && w.pinned), "%s: pin kept away from its x", name);
        }
    }
    for (const auto& w : s.windows)
        if (w.role == role_t::arrival)
        {
            CHECK(moved.count(w.id), "%s: arrival %llu stayed in the center", name, (unsigned long long)w.id);
            // Ruling 10-04: hangs into the center zone at most a little (16 pt), unless too wide.
            const auto& f = layout[w.id];
            double inner_edge = f.cx < mid ? f.cx + w.width * f.s / 2 : f.cx - w.width * f.s / 2;
            double hang = f.cx < mid ? inner_edge - (mid - s.center_half) : (mid + s.center_half) - inner_edge;
            if (hang > 16 + 1.5) ++hanging;
        }
    for (const auto& w : s.windows)
    {
        if (w.role != role_t::resident || !moved.count(w.id)) continue;
        bool under = real_overlap(rect_of(w, {w.cx, w.cy, w.scale, false}), s.solo);
        // Every optionally pushed resident is clear of everything in the final layout.
        if (!under)
        {
            box me = rect_of(w, layout[w.id]);
            bool hit = real_overlap(me, s.solo);
            for (const auto& f : s.fixed) hit |= real_overlap(me, f);
            for (const auto& o : s.windows) if (o.id != w.id) hit |= real_overlap(me, rect_of(o, layout[o.id]));
            CHECK(!hit, "%s: pushed resident %llu overlaps in the final layout", name, (unsigned long long)w.id);
        }
        // Return pass: its exact original spot is not clear (contact) in the final layout.
        if (r.checkpoint != "seed" && r.checkpoint != "baseline")
        {
            box home = rect_of(w, {w.cx, w.cy, w.scale, false});
            bool blocked = conflicts(home, s.solo, s.contact);
            for (const auto& f : s.fixed) blocked |= conflicts(home, f, s.contact);
            for (const auto& o : s.windows) if (o.id != w.id) blocked |= conflicts(home, rect_of(o, layout[o.id]), s.contact);
            CHECK(blocked, "%s: moved resident %llu's original spot is clear", name, (unsigned long long)w.id);
        }
    }
}

static bool same_moves(const result_t& a, const result_t& b)
{
    if (a.status != b.status || a.moves.size() != b.moves.size() || a.checkpoint != b.checkpoint) return false;
    for (size_t i = 0; i < a.moves.size(); ++i)
    {
        const auto& x = a.moves[i], &y = b.moves[i];
        if (x.id != y.id || x.cx != y.cx || x.cy != y.cy || x.scale != y.scale || x.pin != y.pin) return false;
    }
    return true;
}

// ---------------------------------------------------------------- random scenes
static snapshot_t random_scene(std::mt19937& rng, int arrivals, int residents, bool odd_curve = false)
{
    std::uniform_int_distribution<int> pickscreen(0, 2);
    double sizes[3][2] = {{1920, 1080}, {2560, 1440}, {3840, 2160}};
    int k = pickscreen(rng);
    double W = sizes[k][0], H = sizes[k][1];
    std::uniform_real_distribution<double> u(0, 1);
    zones_t z;
    snapshot_t s = screen(W, H, z, u(rng) < 0.5 ? 32 : 0);
    if (odd_curve)
    {
        // A user curve that rises again toward the rail (non-monotone): residents must never grow.
        double base_half = s.center_half, rail = s.rail_width;
        s.scale = [W, base_half, rail] (double x) {
            double fm = std::abs(x - W / 2);
            if (fm <= base_half) return 1.0;
            double t = (fm - base_half) / std::max(1.0, W / 2 - rail - base_half);
            return std::clamp(0.9 - 0.9 * t + 0.6 * t * t, 0.2, 1.0);
        };
    }
    double sw = std::round(W * (0.25 + 0.2 * u(rng))), sh = std::round(H * (0.4 + 0.4 * u(rng)));
    set_solo(s, sw, sh, W / 2 + (u(rng) - 0.5) * W * 0.05, s.workarea.cy() + (u(rng) - 0.5) * H * 0.1);
    uint64_t id = 1;
    for (int i = 0; i < arrivals; ++i)
    {
        double w = std::round(W * (0.15 + 0.3 * u(rng))), h = std::round(H * (0.2 + 0.5 * u(rng)));
        double cx = W / 2 + (u(rng) - 0.5) * 2 * s.center_half * 0.95;
        double cy = s.workarea.y0 + h / 2 + u(rng) * std::max(1.0, s.workarea.height() - h);
        s.windows.push_back(window(id++, role_t::arrival, w, h, cx, cy, 1, u(rng) < 0.1, uint32_t(u(rng) * 50)));
    }
    for (int i = 0; i < residents; ++i)
    {
        double w = std::round(W * (0.15 + 0.3 * u(rng))), h = std::round(H * (0.2 + 0.5 * u(rng)));
        bool left = u(rng) < 0.5;
        double lo = s.center_half + 3, hi = W / 2 - s.rail_width - 3;
        double fm = lo + u(rng) * (hi - lo);
        double cx = representable(left ? W / 2 - fm : W / 2 + fm, w);
        double sc = std::clamp(s.scale(cx), 0.05, 1.0);
        bool pinned = u(rng) < 0.15;
        if (pinned) sc = std::clamp(sc * (0.6 + 0.6 * u(rng)), 0.1, 1.0);
        double cy = s.workarea.y0 + u(rng) * s.workarea.height();
        s.windows.push_back(window(id++, role_t::resident, w, h, cx, cy, sc, pinned, uint32_t(u(rng) * 50)));
    }
    // Docked widgets on the rails, and now and then one protruding into the periphery.
    int widgets = int(u(rng) * 5);
    for (int i = 0; i < widgets; ++i)
    {
        bool left = u(rng) < 0.5;
        double ww = u(rng) < 0.2 ? 420 : 300, wh = 90;
        double y = s.workarea.y0 + 20 + u(rng) * (s.workarea.height() - 130);
        double x0 = left ? 18 : W - 18 - ww;
        s.fixed.push_back({x0, y, x0 + ww, y + wh});
    }
    return s;
}

// ---------------------------------------------------------------- fixtures
static void fixtures()
{
    // Simple solo: three center windows leave, each on its nearer side, clear, in band; the
    // residents nothing lands on are bit-for-bit unmoved.
    {
        auto s = screen(2560, 1440);
        set_solo(s, 1000, 800, 1280, 720);
        s.windows.push_back(window(1, role_t::arrival, 800, 600, 1100, 400));
        s.windows.push_back(window(2, role_t::arrival, 700, 500, 1500, 900));
        s.windows.push_back(window(3, role_t::arrival, 600, 400, 1250, 1100));
        add_resident(s, 4, 700, 500, 300, 300);
        auto r = solve(s);
        check_invariants(s, r, "simple solo");
        CHECK(r.status == status_t::clear, "simple solo: %s", status_name(r.status));
        for (const auto& m : r.moves) CHECK(m.id != 4, "simple solo: resident 4 moved");
        for (const auto& m : r.moves)
            if (m.id == 1) CHECK(m.cx < 1280, "arrival 1 went right");
            else if (m.id == 2) CHECK(m.cx > 1280, "arrival 2 went left");
        std::printf("simple solo: %s via %s, work %llu, spacing %.2f\n", status_name(r.status), r.checkpoint.c_str(),
            (unsigned long long)r.work, r.spacing);
    }
    // An arrival too large for any legal periphery spot: nothing moves (no legal seed).
    {
        zones_t z; z.min_scale = 0.9;
        auto s = screen(1920, 1080, z);
        set_solo(s, 600, 400, 960, 540);
        s.windows.push_back(window(1, role_t::arrival, 1900, 1070, 960, 540));
        auto r = solve(s);
        CHECK(r.status == status_t::unchanged_exhausted && r.moves.empty(), "oversized: %s", status_name(r.status));
    }
    // Fable's W1/W1b (decision 4): a resident 4 pt under the solo target moves vertically at its
    // own x and scale (keeping a pin), never a few points outward, though that travels less.
    for (bool pinned : {false, true})
    {
        auto s = screen(2560, 1440);
        double x = representable(700, 600);
        double sc = pinned ? 0.9 : std::clamp(s.scale(x), 0.05, 1.0);
        s.windows.push_back(window(1, role_t::resident, 600, 400, x, 500, sc, pinned));
        double right = x + 600 * sc / 2;
        s.solo = {right - 4, 600, right + 660, 1300};
        auto r = solve(s);
        check_invariants(s, r, pinned ? "W1b" : "W1");
        bool ok = false;
        for (const auto& m : r.moves)
            if (m.id == 1) ok = std::abs(m.cx - x) < 1e-6 && std::abs(m.scale - sc) < 1e-9 && (!pinned || m.pin);
        CHECK(ok, "%s: the resident did not move vertically at its own x and scale", pinned ? "W1b" : "W1");
    }
    // Fable's W2: a resident that has no legal spot stays under the solo target; the status
    // says so (it is not "clear").
    {
        zones_t z; z.min_scale = 0.9;
        auto s = screen(2560, 1440, z);
        double x = representable(600, 900);
        s.windows.push_back(window(1, role_t::resident, 900, 1700, x, 720, std::clamp(s.scale(x), 0.05, 1.0)));
        double right = x + 900 * s.windows[0].scale / 2;
        s.solo = {right - 60, 300, right + 900, 1100};
        auto r = solve(s);
        CHECK(r.status != status_t::clear, "W2: an immovable resident under the solo reported %s", status_name(r.status));
        bool reported = false;
        for (auto [a, b] : r.overlaps) reported |= a == 1 && b == 0;
        CHECK(reported, "W2: the overlap with the solo target is not listed");
    }
}

static snapshot_t gather_screen()
{
    auto s = screen(1920, 1080);
    s.mode = scottland::spread::mode_t::gather;
    s.screen_width = 1920; s.screen_height = 1080;
    s.workarea = {0, 0, 1920, 1080};
    s.padding = 16; s.center_half = 320; s.rail_width = 40;
    s.scale = [] (double) { return 1.0; };
    s.windows.clear(); s.fixed.clear();
    return s;
}

static void add_gather_resident(snapshot_t& s, uint64_t id, double w, double h, double inner_distance,
    double cy, bool left = true)
{
    double border = left ? s.screen_width / 2 - s.center_half : s.screen_width / 2 + s.center_half;
    double cx = left ? border - inner_distance - w / 2 : border + inner_distance + w / 2;
    s.windows.push_back(window(id, role_t::resident, w, h, cx, cy));
}

static final_t gather_final(const snapshot_t& s, const result_t& r, uint64_t id)
{
    return final_layout(s, r).at(id);
}

static const window_t& gather_input(const snapshot_t& s, uint64_t id)
{
    auto i = std::find_if(s.windows.begin(), s.windows.end(), [=] (const window_t& w) { return w.id == id; });
    if (i == s.windows.end()) std::abort();
    return *i;
}

static double gather_inner_distance(const snapshot_t& s, const window_t& w, const final_t& f)
{
    bool left = w.cx < s.screen_width / 2;
    double border = left ? s.screen_width / 2 - s.center_half : s.screen_width / 2 + s.center_half;
    double inner = left ? f.cx + w.width * f.s / 2 : f.cx - w.width * f.s / 2;
    return std::max(0.0, left ? border - inner : inner - border);
}

static bool same_gather_result(const result_t& a, const result_t& b)
{
    if (a.status != b.status || a.complete != b.complete || a.checkpoint != b.checkpoint || a.reason != b.reason ||
        a.work != b.work || a.arrangements != b.arrangements || a.overlaps != b.overlaps ||
        a.score.overlap != b.score.overlap || a.moves.size() != b.moves.size()) return false;
    for (size_t i = 0; i < a.moves.size(); ++i)
    {
        const auto& x = a.moves[i], &y = b.moves[i];
        if (x.id != y.id || x.cx != y.cx || x.cy != y.cy || x.scale != y.scale || x.pin != y.pin) return false;
    }
    return true;
}

static snapshot_t gather_column()
{
    auto s = gather_screen();
    // All start on the border, so the tie order is midline distance then id.
    add_gather_resident(s, 20, 300, 300, 0, 540);
    add_gather_resident(s, 30, 300, 300, 0, 800);
    add_gather_resident(s, 10, 300, 300, 0, 200);
    return s;
}

static void gather_ga11_best_effort_and_too_wide()
{
    auto crowded = gather_screen();
    crowded.fixed.push_back({40, 0, 640, 1080});
    add_gather_resident(crowded, 1, 100, 100, 190, 540);
    auto r = solve(crowded);
    auto f = gather_final(crowded, r, 1);
    CHECK(r.status == status_t::overlap_exhausted && !r.overlaps.empty(),
        "GA11: no legal spot reports the remaining overlap");
    CHECK(gather_inner_distance(crowded, gather_input(crowded, 1), f) < 1,
        "GA11: best effort ties go to the innermost spot without leaving the side");
    CHECK(f.cy == 540, "GA11: best-effort tie takes the spot nearest the midline");

    auto wide = gather_screen();
    wide.windows.push_back(window(2, role_t::resident, 1200, 300, 400, 540));
    auto too_wide = solve(wide);
    CHECK(too_wide.moves.empty() && too_wide.complete, "GA11: too-wide resident stays exactly put");

    for (bool left : {true, false})
    {
        auto side = gather_screen();
        double border = side.screen_width / 2 + (left ? -side.center_half : side.center_half);
        double band = left ? border - (side.rail_width + EDGE_MARGIN) :
            (side.screen_width - side.rail_width - EDGE_MARGIN) - border;
        double width = band + 12; // wider than the whole band, but no more than twice its width
        double half = width / 2;
        double wide_cx = left ? border - 5 - half : border + 5 + half;
        side.windows.push_back(window(3, role_t::resident, width, 300, wide_cx, 540));
        add_gather_resident(side, 4, 200, 200, 100, 540, left);
        auto placed = solve(side);
        auto wide_final = gather_final(side, placed, 3), small_final = gather_final(side, placed, 4);
        const auto& wide_input = gather_input(side, 3);
        const auto& small_input = gather_input(side, 4);
        box wide_box = rect_of(wide_input, wide_final), small_box = rect_of(small_input, small_final);
        box small_before_box = rect_of(small_input, {small_input.cx, small_input.cy, small_input.scale, false});
        CHECK(wide_final.cx == wide_input.cx && wide_final.cy == wide_input.cy && wide_final.s == wide_input.scale,
            "GA11 wide fixture: too-wide resident stays position- and scale-identical (%s side)", left ? "left" : "right");
        CHECK(normalized_overlap(wide_box, small_before_box) > 0.10,
            "GA11 wide fixture: later resident starts beyond the overlap limit (%s side)", left ? "left" : "right");
        CHECK(normalized_overlap(wide_box, small_box) <= 0.10 + 1e-9,
            "GA11 wide fixture: later resident treats the fixed wide resident as an obstacle (%s side)",
            left ? "left" : "right");
    }
    std::printf("Gather GA11: best effort and too-wide resident\n");
}

static void gather_ga15_caps()
{
    auto empty = gather_screen();
    auto no_periphery = solve(empty);
    CHECK(no_periphery.status == status_t::unavailable && no_periphery.moves.empty() && no_periphery.complete,
        "GA15: a screen with no periphery remains unchanged");

    auto movable = gather_screen();
    for (size_t i = 0; i < MAX_MOVABLE + 1; ++i)
        movable.windows.push_back(window(i + 1, role_t::resident, 10, 10, 300, 100));
    auto too_many = solve(movable);
    CHECK(too_many.status == status_t::unavailable && too_many.moves.empty() && too_many.complete,
        "GA15: more than 128 movable windows is unavailable without changes");

    auto obstacles = gather_screen();
    obstacles.windows.push_back(window(1, role_t::resident, 100, 100, 300, 540));
    obstacles.fixed.resize(MAX_OBSTACLES, box{0, 0, 1, 1});
    auto too_many_obstacles = solve(obstacles);
    CHECK(too_many_obstacles.status == status_t::unavailable && too_many_obstacles.moves.empty() &&
        too_many_obstacles.complete, "GA15: more than 256 obstacles is unavailable without changes");
    std::printf("Gather GA15: per-screen caps\n");
}

static void gather_ga18_cap_and_determinism()
{
    auto s = gather_column();
    auto synchronous = solve(s);
    auto repeated = solve(s);
    CHECK(synchronous.complete && same_gather_result(synchronous, repeated),
        "GA18: repeated synchronous solves produce the same complete result");

    job_t job(s);
    int steps = 0;
    while (!job.step(std::chrono::nanoseconds(0)) && steps++ < 1000000) {}
    CHECK(job.finished() && same_gather_result(synchronous, job.current()),
        "GA18: zero-allowance slices produce the same complete result");

    CHECK(synchronous.work > 1, "GA18: fixture spends enough work for a one-unit cap boundary");
    if (synchronous.work > 1)
    {
        auto cut = s; cut.work_cap = synchronous.work - 1;
        auto clipped = solve(cut), clipped_again = solve(cut);
        CHECK(clipped.status == status_t::unchanged_budget && !clipped.complete && clipped.moves.empty(),
            "GA18: a cap just short of completion discards the whole gathered arrangement");
        CHECK(same_gather_result(clipped, clipped_again), "GA18: the capped outcome is deterministic");
    }
    std::printf("Gather GA18: completion cap and deterministic slices\n");
}

// Destroying an unfinished job unwinds it (no leak, no crash) and its result stays usable.
static void cancellation()
{
    std::mt19937 rng(11);
    for (int c = 0; c < 50; ++c)
    {
        auto s = random_scene(rng, 6, 12);
        auto job = std::make_unique<job_t>(s);
        for (int k = 0; k < c % 7; ++k) job->step(std::chrono::nanoseconds(0));
        auto r = job->current();
        char name[32]; std::snprintf(name, sizeof name, "cancelled %d", c);
        check_invariants(s, r, name);
        job.reset();
    }
}

static void timing()
{
    std::printf("timing (this build; final.md asks for these numbers):\n");
    for (int n : {5, 20, 50})
    {
        std::mt19937 rng(100 + n);
        std::vector<double> ms; std::vector<uint64_t> units; int complete = 0;
        double slice_max = 0;
        for (int c = 0; c < 30; ++c)
        {
            int arrivals = std::max(1, n / 4), residents = n - arrivals;
            auto s = random_scene(rng, arrivals, residents);
            s.work_cap = UINT64_MAX / 4;
            auto t0 = std::chrono::steady_clock::now();
            auto r = solve(s);
            double t = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
            ms.push_back(t); units.push_back(r.work); complete += r.complete;
            job_t job(s);
            while (!job.step(std::chrono::microseconds(1000))) {}
            slice_max = std::max(slice_max, std::chrono::duration<double, std::milli>(job.longest).count());
        }
        std::sort(ms.begin(), ms.end()); std::sort(units.begin(), units.end());
        std::printf("  %2d windows: uncapped median %.2f ms, max %.2f ms; work median %llu, max %llu; "
            "longest 1 ms slice %.3f ms; %d/30 complete\n", n, ms[ms.size() / 2], ms.back(),
            (unsigned long long)units[units.size() / 2], (unsigned long long)units.back(), slice_max, complete);
    }
}


// Example layouts for a human to look at: before (dashed) and after, the solo target in grey.
static void write_svg(const snapshot_t& s, const result_t& r, const std::string& path)
{
    FILE *f = std::fopen(path.c_str(), "w");
    if (!f) return;
    double k = 800.0 / s.screen_width;
    std::fprintf(f, "<svg xmlns='http://www.w3.org/2000/svg' width='%.0f' height='%.0f'>\n", s.screen_width * k + 10,
        s.screen_height * k + 40);
    std::fprintf(f, "<rect width='100%%' height='100%%' fill='white'/>\n");
    double mid = s.screen_width / 2;
    auto band = [&] (double x0, double x1, const char *fill) {
        std::fprintf(f, "<rect x='%.1f' y='0' width='%.1f' height='%.1f' fill='%s'/>\n", x0 * k, (x1 - x0) * k,
            s.screen_height * k, fill);
    };
    band(mid - s.center_half, mid + s.center_half, "#eef6ff");
    band(0, s.rail_width, "#f4f4f4"); band(s.screen_width - s.rail_width, s.screen_width, "#f4f4f4");
    auto rect = [&] (const box& b, const char *style) {
        std::fprintf(f, "<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' %s/>\n", b.x0 * k, b.y0 * k,
            b.width() * k, b.height() * k, style);
    };
    rect(s.solo, "fill='#999' fill-opacity='0.5' stroke='black'");
    for (const auto& b : s.fixed) rect(b, "fill='#c9a' fill-opacity='0.6'");
    auto layout = final_layout(s, r);
    for (const auto& w : s.windows)
    {
        box before = rect_of(w, {w.cx, w.cy, w.scale, false});
        box after = rect_of(w, layout[w.id]);
        const char *color = w.role == role_t::arrival ? "#d33" : (layout[w.id].moved ? "#d80" : "#36c");
        char style[160];
        if (layout[w.id].moved)
        {
            std::snprintf(style, sizeof style, "fill='none' stroke='%s' stroke-dasharray='4 3' stroke-opacity='0.6'", color);
            rect(before, style);
            std::fprintf(f, "<line x1='%.1f' y1='%.1f' x2='%.1f' y2='%.1f' stroke='%s' stroke-opacity='0.5'/>\n",
                w.cx * k, w.cy * k, layout[w.id].cx * k, layout[w.id].cy * k, color);
        }
        std::snprintf(style, sizeof style, "fill='%s' fill-opacity='0.25' stroke='%s'", color, color);
        rect(after, style);
        std::fprintf(f, "<text x='%.1f' y='%.1f' font-size='11' fill='%s'>%llu</text>\n", after.x0 * k + 2,
            after.y0 * k + 12, color, (unsigned long long)w.id);
    }
    std::fprintf(f, "<text x='4' y='%.1f' font-size='12'>%s via %s; spacing %.1f; work %llu</text>\n",
        s.screen_height * k + 20, status_name(r.status), r.checkpoint.c_str(), r.spacing, (unsigned long long)r.work);
    std::fprintf(f, "</svg>\n");
    std::fclose(f);
}

static void examples(const std::string& dir)
{
    std::mt19937 rng(424242);
    for (int c = 0; c < 8; ++c)
    {
        auto s = random_scene(rng, 2 + c % 5, 3 + (c * 3) % 11);
        auto r = solve(s);
        write_svg(s, r, dir + "/example-" + std::to_string(c) + ".svg");
        check_invariants(s, r, ("example " + std::to_string(c)).c_str());
        if (c == 4)
            for (const auto& w : s.windows)
            {
                auto f = final_layout(s, r)[w.id];
                std::printf("  %llu %s %gx%g at (%g,%g) s=%.3f%s -> (%g,%g) s=%.3f\n", (unsigned long long)w.id,
                    w.role == role_t::arrival ? "arrival" : "resident", w.width, w.height, w.cx, w.cy, w.scale,
                    w.pinned ? " pinned" : "", f.cx, f.cy, f.s);
            }
    }
}

static void gather_fixtures()
{
    gather_ga11_best_effort_and_too_wide();
    gather_ga15_caps();
    gather_ga18_cap_and_determinism();

    // GA-9: three equal-height windows form the example's 10% border column and settle calmly.
    {
        auto s = screen(1920, 1080);
        s.mode = scottland::spread::mode_t::gather;
        s.scale = [] (double) { return 1.0; };
        s.windows = {
            window(10, role_t::resident, 300, 300, 500, 540),
            window(11, role_t::resident, 300, 300, 300, 300),
            window(12, role_t::resident, 300, 300, 150, 780),
        };
        auto first = solve(s);
        auto layout = final_layout(s, first);
        double border = s.screen_width / 2 - s.center_half;
        CHECK(first.complete && first.moves.size() == 3, "gather: three-window example did not place all residents");
        CHECK(std::abs(layout.at(10).cx + 150 - border) <= 1.5 && std::abs(layout.at(10).cy - 540) <= 0.5 &&
              std::abs(layout.at(11).cx + 150 - border) <= 1.5 && std::abs(layout.at(11).cy - 270) <= 1.0 &&
              std::abs(layout.at(12).cx + 150 - border) <= 1.5 && std::abs(layout.at(12).cy - 810) <= 1.0,
            "gather: GA-9 column missed border/midline positions: A=(%.2f,%.2f), B=(%.2f,%.2f), "
            "C=(%.2f,%.2f), border=%.2f", layout.at(10).cx, layout.at(10).cy, layout.at(11).cx,
            layout.at(11).cy, layout.at(12).cx, layout.at(12).cy, border);
        CHECK(normalized_overlap(rect_of(s.windows[0], layout.at(10)), rect_of(s.windows[1], layout.at(11))) <= 0.10 + 1e-9 &&
              normalized_overlap(rect_of(s.windows[0], layout.at(10)), rect_of(s.windows[2], layout.at(12))) <= 0.10 + 1e-9 &&
              normalized_overlap(rect_of(s.windows[1], layout.at(11)), rect_of(s.windows[2], layout.at(12))) <= 0.10 + 1e-9,
            "gather: GA-9 column exceeds the overlap limit");
        auto settled = s;
        for (auto& w : settled.windows)
        {
            const auto& f = layout.at(w.id);
            w.cx = f.cx; w.cy = f.cy; w.scale = f.s;
        }
        CHECK(solve(settled).moves.empty(), "gather: second press moved the settled three-window column");
        auto sync = solve(s);
        job_t sliced(s);
        size_t slices = 0;
        while (!sliced.step(std::chrono::nanoseconds(0)) && ++slices < 100000) {}
        CHECK(sliced.finished() && same_moves(sync, sliced.current()),
            "gather: sliced GA-9 solve differs from synchronous result");
    }
    // A compositor admission stop is an explicit unavailable result, never a dropped or partial solve.
    {
        auto s = screen(1920, 1080);
        s.mode = scottland::spread::mode_t::gather;
        s.unavailable_reason = "more obstacles than spread considers";
        add_resident(s, 6, 500, 400, 420, 250);
        auto r = solve(s);
        CHECK(r.status == status_t::unavailable && !r.complete && r.moves.empty() &&
              r.reason == s.unavailable_reason,
            "gather: compositor admission failure was not reported without moves");
    }
}

int main(int argc, char **argv)
{
    if (argc > 2 && !std::strcmp(argv[1], "--svg")) { examples(argv[2]); std::printf("%d failures\n", failures); return 0; }
    if (argc == 2 && !std::strcmp(argv[1], "--gather-only"))
    {
        gather_fixtures();
        std::printf("%d Gather checks, %d failures\n", checks, failures);
        return failures ? 1 : 0;
    }
    bool bench = argc > 1 && !std::strcmp(argv[1], "--bench");
    fixtures();
    gather_fixtures();
    cancellation();
    if (bench) timing();
    std::printf("arrivals hanging more than 16 pt into the center zone (too wide to avoid it): %d\n", hanging);
    std::printf("%d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
