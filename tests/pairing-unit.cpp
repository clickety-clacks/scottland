// WK36 pairing fit math and WK35/WK36 hint-hold detection, without Wayfire.
#include "alt-mode.hpp"
#include "pairing.hpp"
#include <cmath>
#include <cstdint>
#include <iostream>
#include <vector>
using namespace scottland::windowing;
int passed = 0, failed = 0;
void check(bool ok, const char* name) { std::cout << (ok ? "PASS  " : "FAIL  ") << name << '\n';
    if (ok) ++passed; else ++failed; }
bool near(double a, double b, double e = 1e-6) { return std::abs(a - b) <= e; }

int main()
{
    const double gap = 32.0 / 3.0, pad = 32.0 / 3.0 + 5; // HALO and WP7's SCREEN_PADDING
    const rectangle screen{0, 0, 1600, 1000};
    auto left_edge = [] (pair_size s, pair_layout f) { return f.left.x - s.width * f.scale / 2; };
    auto right_edge = [] (pair_size s, pair_layout f) { return f.right.x + s.width * f.scale / 2; };

    // Too wide: one shared factor, just enough to go edge to edge.
    pair_size wide{1200, 700}, other{1000, 500};
    auto f = fit_pair(wide, other, screen, gap, pad);
    check(near(f.scale, 1600.0 / 2200), "too wide: scaled by one shared factor just enough to fit");
    check(near(left_edge(wide, f), 0) && near(right_edge(other, f), 1600) && f.gap == 0,
        "scaled pair spans the screen edge to edge with no gap");

    // Hint holds (WK35/WK36). A press acts immediately; only a held press past the delay pairs.
    alt_mode mode; uint64_t focus = 1; std::vector<cycle_step> moves;
    std::vector<std::pair<uint64_t, uint64_t>> pairs; std::vector<uint64_t> solos;
    mode.select = [&] (uint64_t id, bool) { focus = id; };
    mode.move = [&] (uint64_t, cycle_step d) { moves.push_back(d); };
    mode.cycle_side = [] (uint64_t, bool) { return false; };
    mode.close = [] (uint64_t) {};
    mode.focused = [&] () { return focus; };
    mode.pair = [&] (uint64_t held, uint64_t partner) { pairs.emplace_back(held, partner); };
    mode.solo = [&] (uint64_t id) { solos.push_back(id); };
    const std::vector<hint_entry> entries{{1, 0, zone::center, false}, {2, 1, zone::center, false},
        {3, 2, zone::left_rail, true}};
    auto reset = [&] (uint64_t focused) { mode.end(); focus = focused; moves.clear();
        pairs.clear(); solos.clear(); mode.begin(entries, focused); };
    using D = destination;
    using S = cycle_step;
    const S periphery{D::periphery, false}, widget{D::widget, false};

    reset(1); mode.letter('s', 1000);
    check(!mode.hold_due(1499) && pairs.empty(), "no pairing before the 500 ms default hold");
    check(mode.hold_due(1500) && pairs == std::vector<std::pair<uint64_t, uint64_t>>{{2, 1}} && !mode.hold_waiting(),
        "holding until the delay pairs the held window with the window focused before the press");
    // Double-tap versus hold (2026-10-07): a double-tap is two releases within the
    // double-tap delay, and a hold on the second press expires it; the hold wins.
    reset(1); mode.double_tap_delay = 300;
    mode.letter('s', 1000); mode.release('s', 1050); mode.letter('s', 1100);
    check(!mode.hold_due(1599) && mode.hold_due(1600) && solos == std::vector<uint64_t>{2} && pairs.empty() &&
        moves.empty(), "tap to select, then tap and hold, solos: the hold expires the double-tap");
    mode.release('s', 1700);
    check(moves.empty() && solos.size() == 1, "releasing that hold neither double-taps nor taps");
    reset(1); mode.letter('s', 1000); mode.release('s', 1050); mode.letter('s', 1100); mode.release('s', 1350);
    check(moves == std::vector<S>{widget}, "two releases exactly the delay apart are a double-tap");
    reset(1); mode.letter('s', 1000); mode.release('s', 1050); mode.letter('s', 1100); mode.release('s', 1351);
    check(moves == std::vector<S>{periphery} && solos.empty(),
        "a second release past the delay is a second tap, the next cycle step");

    reset(1);
    mode.letter('s', 1000);
    mode.release('s', 1050);
    mode.release('a', 1400);
    mode.letter('s', 1450);
    mode.release('s', 1500);
    check(moves == std::vector<S>{periphery}, "an unrelated release cannot extend the repeat interval");

    reset(1);
    mode.letter('s', UINT32_MAX - 100);
    mode.release('s', UINT32_MAX - 40);
    mode.letter('s', 99);
    mode.release('s', 139); // 180 ms after the first release, across timestamp wrap.
    check(moves == std::vector<S>{widget}, "release-based repeat timing survives the monotonic timestamp wrap");

    std::cout << passed << " passed, " << failed << " failed\n";
    return failed ? 1 : 0;
}
