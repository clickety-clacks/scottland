#include "rail-make-room.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <functional>
#include <limits>
#include <random>
#include <vector>

using scottland::rail::interval_t;
using scottland::rail::solver_t;
using scottland::rail::status_t;

static int passed = 0, failed = 0;

static void check(bool ok, const char *name)
{
    std::cout << (ok ? "PASS  " : "FAIL  ") << name << '\n';
    if (ok) ++passed; else ++failed;
}

static bool legal(const std::vector<interval_t>& items, const std::vector<double>& offsets,
    double top, double bottom)
{
    if (items.size() != offsets.size()) return false;
    for (size_t i = 0; i < items.size(); ++i)
        if (items[i].lo + offsets[i] < top - 1e-8 || items[i].hi + offsets[i] > bottom + 1e-8)
            return false;
    return true;
}

int main()
{
    {
        // Exactly full around where the card was put: six cards 1 px apart fit around the
        // drop at the one spot packing leaves for it; seven touching cards fill the rail and
        // then the cards overlap the drop (it doesn't move), staying on the rail.
        solver_t exact;
        std::vector<interval_t> six;
        for (int i = 0; i < 6; ++i) six.push_back({(uint64_t)i, 24.0 + i * 97, 120.0 + i * 97});
        exact.begin(six);
        const double lo = 24 + 3 * 97, height = 696 - 24 - (6 * 96 + 4) - 2;
        auto fits = exact.solve(lo, lo + height, 24, 696);
        solver_t full;
        std::vector<interval_t> seven;
        for (int i = 0; i < 7; ++i) seven.push_back({(uint64_t)i, 24.0 + i * 96, 120.0 + i * 96});
        full.begin(seven);
        check(fits == status_t::clear && full.solve(32, 128, 24, 696) == status_t::overlap &&
            legal(seven, full.shifts(), 24, 696), "overlap only when the rail is truly full");
    }
    {
        // Brute force on small integer rails: around the drop where it was put, among the
        // orders that placement allows, no in-order placement on the pixel grid (1 px apart)
        // moves less than the solver.
        std::mt19937 random(17);
        bool optimal = true;
        int cases = 0;
        for (int trial = 0; trial < 120 && optimal; ++trial)
        {
            const int length = 30 + int(random() % 20), n = 1 + int(random() % 3);
            std::vector<interval_t> items;
            int y = int(random() % 6);
            for (int i = 0; i < n; ++i)
            {
                int h = 3 + int(random() % 8);
                if (y + h > length) break;
                items.push_back({uint64_t(i), double(y), double(y + h)});
                y += h + int(random() % 6);
            }
            if (items.empty()) continue;
            int dh = 3 + int(random() % 8), dlo = int(random() % (length - dh + 1));
            const double center = dlo + dh / 2.0;
            solver_t solver;
            solver.begin(items);
            auto status = solver.solve(dlo, dlo + dh, 0, length);
            double cost = 0;
            for (double s : solver.shifts()) cost += s * s;
            const int m = int(items.size());
            double brute = std::numeric_limits<double>::infinity();
            for (int k = 0; k <= m; ++k)
            {
                bool allowed = true;
                for (int i = 0; i < m; ++i)
                    allowed &= !(items[i].hi < center && i >= k) && !(items[i].lo > center && i < k);
                if (!allowed) continue;
                std::vector<int> pos(m, 0);
                std::function<void(int, int)> go = [&] (int i, int from)
                {
                    if (i == m)
                    {
                        double c = 0;
                        for (int j = 0; j < m; ++j) c += std::pow(pos[j] - items[j].lo, 2);
                        brute = std::min(brute, c);
                        return;
                    }
                    const int h = int(items[i].hi - items[i].lo);
                    const int gap = i ? std::min(1, int(items[i].lo - items[i - 1].hi)) : 0;
                    for (int p = i ? from + gap : 0; p + h <= length; ++p)
                    {
                        if (i < k ? p + h > dlo - 1 : p < dlo + dh + 1) continue;
                        pos[i] = p;
                        go(i + 1, p + h);
                    }
                };
                go(0, 0);
            }
            if (!std::isfinite(brute)) continue;  // only touching or overlapping layouts exist
            ++cases;
            const auto& shifts = solver.shifts();
            bool feasible = status == status_t::clear && legal(items, shifts, 0, length);
            for (int i = 0; feasible && i < m; ++i)
            {
                double lo = items[i].lo + shifts[i], hi = items[i].hi + shifts[i];
                // A card pinned at an end may touch the drop without overlapping it.
                bool above = hi <= dlo + 1e-6, below = lo >= dlo + dh - 1e-6;
                feasible = (above || below) && !(items[i].hi < center && below) &&
                    !(items[i].lo > center && above);
                if (i)
                {
                    double gap = std::min(1.0, items[i].lo - items[i - 1].hi);
                    feasible &= lo >= items[i - 1].hi + shifts[i - 1] + gap - 1e-6;
                }
            }
            optimal &= feasible && cost <= brute + 1e-6;
            if (!optimal)
                std::cout << "INFO  brute mismatch trial " << trial << " cost " << cost << " grid " << brute << "\n";
        }
        check(optimal && cases > 0, "legal rail placement costs no more than the best grid placement with one-pixel clearance");
        std::cout << "INFO  brute-force cases=" << cases << "\n";
    }
    std::cout << "rail-make-room unit: " << passed << " passed, " << failed << " failed\n";
    return failed ? 1 : 0;
}
