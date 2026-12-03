# Window keys and placement

Alt is Scottland's window key. Hold it alone for `scottland/alt_hold_delay` milliseconds
(default 300, range 1–3000) to enter **window mode** and show hints. Quick Alt+Tab belongs to
the center-window switcher (WK32); other quick chords keep their app/desktop routing with no replay or input delay. After entry, Space opens the window filter and Backslash gathers every screen (WK43). This is core desktop behavior, independent of integrations.

The controller (`alt-mode.*`), rectangle placement (`placement.*`), bounded overlap solver (`declutter.*`),
inertial axes (`inertia.*`), and compositor overlay (`hint-overlay.*`, with pure palette/contrast math in `hint-style.hpp`) are separate from Wayfire integration.
The desktop model's `window_state_t` owns normalized zone centers, the last side, hint slot,
and pending rail placement; its desktop snapshot publishes them and its atomic handover preserves
them on reload. `windowing-bridge.hpp` adapts the independent algorithms to `model.windows` and
`model.widgets`; widget changes use the existing lifecycle transitions. Cycled rail placement is refined
from the widget's pending size and applies drop and gravity together in its mapping transaction;
cycle-placement geometry notifications only record the committed memory, never issue a corrective move.
Keyboard resize separately recenters late client commits and recovers boundary overflow (WK21). Hint offsets and overlays
remain rendering resources, never geometry or memory inputs.

## Invariants

Status: **implemented (headless)** means real keyboard/pointer input in an isolated headless
Scottland, or the named pure unit suite. **verified** additionally means exercised
on a physical session. This change is not tested on either machine's live display.

| ID | Invariant | Status |
|---|---|---|
| WK1 | Alt alone enters hints only after the configurable short hold (300 ms default). Any other key or Ctrl, Shift, or Super already held, or pressed before the timeout, cancels eligibility for that entire Alt chord. Quick Alt+letter keeps app behavior; quick Alt+Tab and Alt+Shift+Tab use WK32. Both Alt keys are supported; pressing both before entry is not Alt alone. | implemented (headless) |
| WK2 | After entry, every unclaimed key belongs to Scottland until the last held Alt is released, including Ctrl/Super combinations and unassigned keys. Presses and matching releases are consumed; hints/cycles act once per physical press; arrows add impulses on presses and auto-repeat (WK17). Focused-surface key-layer claims retain ordinary delivery (KL7), including while hints are visible; a claimed press before entry cancels the hold. Alt itself is delivered immediately and its matching release is delivered, so quick app chords have no added delay or synthetic replay. | implemented (headless) |
| WK3 | Alt release exits window mode and removes hints. Esc removes hints, stops any remaining keyboard motion at the user's current result (WK22), and keeps keys captured until Alt release. When `scottland/window_avoidance_always` is off, avoidance offsets ease home on either exit (WK13/WK27); when on, the visual reservation continues outside Window mode. `scottland/hint_avoidance_always` remains a compatibility alias. Explicit cycles and moves remain committed; the next entry starts a new cycle from the current zone, skipping select if already selected. | implemented (AMD test host stipc, 2026-10-03) |
| WK4 | Every mapped top-level window and every widget has a large, click-through compositor hint in session palette colors, attached to the most open visible portion of ordinary windows (WK31); widgets use the exterior attachment in WK26, expanded or collapsed. Dialogs are selectable but retain WG1's protection against widgetizing. | implemented (headless) |
| WK5 | Assignment follows opening order, with `a s d f g h j k l q w e r t y u i o p z x c v b n m`. Each window retains its underlying slot while open, including as a widget and across reload; closed slots can be reused. On each Window Mode entry, the currently represented windows are ranked by those slots and receive compact hint positions for that invocation. The shortest common prefix-free labels cover that compact set: single letters are used through the existing 26-key order, and extra letters only for overflow. Labels remain stable for surviving windows while that invocation stays open; a later entry compacts the current set again, including a survivor whose underlying slot was high. Closing a trailing overflow position can shrink labels during the active invocation without changing surviving positions. Badges follow Vimarchy: a circle (in the visible window region per WK31, beside widgets per WK26) sized `clamp(min(displayed width, displayed height) × 0.34, 72, 132)` logical px, 21% hint-color fill, bold uppercase letters at 62% of badge height (46% for multiple letters). WK31 caps ordinary circles to visible clearance and supplies a readable fragment floor. Output scale affects raster resolution, never logical badge size. | implemented (headless) |
| WK6 | A window’s first hint selects, focuses, and raises it only if it is not already selected/focused. If already selected (including by Tab), the first press goes straight to the next zone. A widget’s first hint selects and focuses without opening (WK30); if already selected, its hint goes straight to center. Selecting another hint resets the previous selection’s cycle. | implemented (headless) |
| WK7 | All starting zones follow one start-relative five-step loop. Steps 1–3 visit the other two zones on the start side, toward center first, then return to the start; steps 4 and 5 visit the periphery and then the widget on the other side; the next press repeats from step 1 (product owner, 2026-10-07). The start is the window’s zone when cycling begins in this Alt hold (before selecting/opening). The start side is the start zone’s side for a periphery window or widget, and WP3’s side for a window starting in the center; the other side is the opposite side of the same output. Start and start side stay fixed until another hint or Tab selection or the hold ends, so steps 1–3 return to the start side after the other side was visited. Every slow press after selection moves the window: no two consecutive steps go to the same place. A window that cannot be a widget (WG1, such as a dialog) skips both widget steps, so it loops center, periphery and the other periphery in start-relative order (core PO, 2026-10-07). See the cycle rule below. | 0.4 port candidate; isolated tests, exact-head review, required checks and real-input acceptance pending |
| WK8 | A periphery-start loop visits center → widget → periphery → other periphery → other widget repeatedly (WK7). | 0.4 port candidate; isolated tests, exact-head review, required checks and real-input acceptance pending |
| WK9 | A widget-start loop visits center → periphery → widget → other periphery → other widget repeatedly; selection leaves its first center step for the next slow hint (WK6/WK30). | 0.4 port candidate; isolated tests, exact-head review, required checks and real-input acceptance pending |
| WK10 | Tab and Shift+Tab select the next/previous window or widget in hint order, wrapping. Tab focuses a widget without opening it; its hint opens it. F4 closes the selected window and its widget through normal linked lifecycle, preserving save-confirmation behavior. | implemented (headless) |
| WK11 | Super+Alt resize (L20) and Alt with Ctrl/Shift held first never show hints. Starting a drag suppresses hints for that chord, even after drop; unless `scottland/window_avoidance_always` is on, window avoidance then eases away (WK13/WK27). Shift during a drag pins scale (L31). Adding any modifier after entry stays in the mode (WK2). | implemented (AMD test host stipc, 2026-10-03) |
| WK12 | Alt still works in full screen (FS1). While hints are active, widgets slide back for their hints (shown expanded, WG16, as are hidden and collapsed widgets outside full screen); on release/cancel they slide away again if full screen remains in front. Asking does not end full screen or notification holding. An explicit cycle exits full screen before moving, preserves the previous center memory, and queues rapid steps through the exit transaction. | implemented (headless) |
| WK13 | **Window avoidance: the peeking strip** (P12, P13; the product owner's peek-strip decisions 1–9, 2026-10-04). By default it exists only while Window mode is active; Alt release or Esc returns temporary offsets to zero unless the user moved the window meanwhile. `scottland/window_avoidance_always` (default on; Settings label “Window avoidance”) keeps it on outside that mode; `scottland/hint_avoidance_always` remains a compatibility alias. **One engine, two tests** (`core/plugin/src/peek.cpp`): each window behind others takes the nearest offset at which it shows a free rectangle on screen. Always on, the rectangle is a strip 24 × 100 pt × text scale, in either orientation, at an edge or through a gap between front windows (decisions 1, 4, 7); a strip dimension larger than the window shrinks to the window's. In Window mode it is first room for the window's full hint, then room for the 48 pt × text-scale minimum hint, then the strip (decisions 2, 5): windows are nudged temporarily and return to their peek offsets when Window mode ends. pt are logical pixels: independent of output scale and not shrunk by zone scale; rectangles are drawn frames (zone scale applied, avoidance offset excluded); the strip must lie in the output's work area (not under a panel). **Only the covered window moves**: front windows never move for rear ones, so a pass goes front to back and each result is final when computed. The search is exact: candidate placements come from obstacle edges and the window's own reach, and their coverage is computed in one grid pass (no sampling, no rays, no give-up state). **Limits:** the displayed center stays in the window's own zone (P13: the center zone, or its periphery without the rail; decision 6) and vertically inside the work area (decision 8: no top/bottom band); its edges may hang past both. **The focused window never moves for avoidance** (during a drag, that is the window under the user's hand). Peeking is temporary and never moves a window's true location, so it never violates "stays put": pair members (WK36), the solo window and a window dropped to accept an audition get no special status, and when unfocused any of them that is covered peeks like any other (product owner, 2026-10-05). A focused window completely covered by something that stays in front of it (a widget card, once a dropped window's hold above the widgets ends) stays hidden until it is unfocused or raised; this focused no-peek rule was settled on 2026-10-07 (docs/rulings.md). What covers what is re-checked whenever the scene's stacking or enabled state changes (for example when a dropped window's hold above the widgets ends, L29), not only on geometry and focus changes. **Direction (decision 8):** smallest move, with a soft preference for peeking toward the window's position relative to the window covering it most: a move in any other direction counts double (`peek_direction_weight`). A window with no room on any rung inside its limits does not move (`no_room`, P2) and only its hint is placed (WK31). **Per-screen live avoidance (10-07):** a glide on one screen switches only that screen to live window avoidance, not all screens. **Calm (P11):** while live (drag, drag coast, keyboard motion or glide), a window keeps its current way (the least offset within 16 px of its target) unless the least offset within 64 px per axis of where it is drawn is more than 6 px smaller. Every rung is tried this way first, so a smaller hint nearby beats a full one far away; only when no rung has a kept or near way does it take, down the ladder again, the feasible offset nearest where it is drawn. At rest it takes the least offset, unless its current way is within 6 px of it. Live to rest is a layout change, so the rest rule runs once after a drag. Targets ease 0.18 per tick with a 1000 px/s cap; reduced motion snaps. **Passes (P8):** one front-to-back pass per output over a snapshot, resumable in slices of `peek_slice_units` work units (170,000: 1.45 ms on the x86 test machine, 1.23 ms on the ARM test machine) and paused 1.5 ms into the refresh (a slice may overrun by one query; the refresh stays within 2 ms); results never depend on slicing. A layout change during a pass lets it finish on its snapshot and starts the next pass at once from the newest layout, so rear windows lag a moving front window by at most one pass; a change of windows or stacking starts over (previous targets hold). Solves are requested at most every 16 ms; a settled layout stops ticking. `scottland/hints` reports per window `outcome` (visible, moved, no_room, pending), `rung`, `rule` (K keep, N near, Y any, H home), `room` and `drawn`, and per pass units and slices. Offsets are scene-only: they never alter geometry, zone, scale, memory or widget state, and never widgetize a window, except that grabbing a shifted window commits its offset as its real position (WK27). Explicit user moves and cycles remain real. Grabbing a shifted window keeps it where it is drawn and commits that as its position; selecting it by its hint returns it to its true position (decision 9, WK27). | historical verification (2026-10-04): `tests/peek-strip-test.sh` (40 checks) and `tests/peek-unit.sh` (55 checks), including screenshot-measured strips. These results predate the settled 10-07 focused no-peek rule and do not establish it on current 0.3. Current 0.3 source contains the focused anchor, but no current-target runtime acceptance for that rule is recorded. The 0.4 focused-window source change and its unit results are complete; compositor/device acceptance remains unverified. |
| WK14 | Each assignment has a deterministic distinct color across a 160° hue arc opposite the session accent, with successive slots far apart; opening/closing other windows does not recolor retained letters. Scheme, background, foreground and accent come from `SCOTTLAND_PALETTE`, or the session's `<display>.palette.json`; an atomic palette-file change wakes the hint refresh, and reads are rate-limited to 250 ms while a step is running. Scheme chooses saturation/lightness; lightness is adjusted to at least 3:1 WCAG contrast against the theme background and a typical surface after compositing both tints. Each drawn window and widget card gets a hint-color tint over its whole extent in one layer above all windows and cards, including fullscreen bounds. Overlapping tints use ordinary rear-first translucent layering (settled option A), each at WK38 strength. There are no Window-mode strokes, with Goo on or off: no window/card border, WK37 outline or fullscreen rim. Hint circles, letters, backgrounds, rims and press flashes stay above the layer; the goo and fallback halo keep their dye. Scottland Settings and other Scottland overlays stay above the tint, untinted. Release, Esc, replacement and unload clear the tint and transient dye without altering focus/attention state. | current 0.3 integration candidate; author checks pending |
| WK15 | Repeating the same hint within `scottland/window_double_tap_delay` (default 300 ms, range 1–3000, inclusive) sends its window to the rail immediately; if already a widget, it does nothing unless a WK34 hint peek is active, where the repeat takes WK30's center step. The interval starts at the first hint's final key release and ends at the repeated hint's first physical key press; holding a key or typing the rest of the repeated hint does not spend that interval. The first complete hint still acts immediately on press. Slower presses keep cycling. After the shortcut, slow cycling resumes after the widget step on that side; from an other-side rail at step 1, and at center for a widget start sent back to its own rail. A repeat that cannot send its window to a rail (WG1, such as a dialog) leaves it and its cycle where they were (WK7). Tab, another hint, Alt release or cancellation resets double-tap recognition; so does a hint hold (WK39). | verified on AMD test host with human timing, 2026-10-04 |
| WK16 | Double-taps use physical presses and a final-key release between complete hints, never key repeat, and apply only in window mode. With prefix-free multi-letter hints, repeat the complete hint to invoke the same shortcut; timing is latched at its first letter, but repeating a prefix alone does not move a window. | verified on AMD test host with human timing, 2026-10-04 |
| WK17 | In entered Alt window mode, each unclaimed arrow press (including auto-repeat) adds a fixed impulse to its axis's surviving velocity, clamped independently to a maximum. Movement and resize each use their own constant deceleration (S14), integrated until zero including the final partial tick, with no restarted position animation. The shipped defaults (924.76516 px/s impulse and 3375.209086 px/s² deceleration) travel 126.69 logical px per impulse. Hints/cycles retain physical-press-only behavior. | implemented (headless) |
| WK18 | Arrows target the hint/Tab-selected window if selected this hold, otherwise the currently focused window (a focused widget represents its app). Different windows retain independent coasts. Left/Right change x, Up/Down change y; diagonals combine independent axes. An arrow on fullscreen explicitly exits it and waits for restored geometry before applying queued impulses. A later explicit cycle stops that window's coast before its lifecycle/placement action. Closing/unmapping or having no output discards its motion safely. | implemented (headless) |
| WK19 | Ordinary arrow pushes follow their center's zone and scale live (L5/L8), and clear an old pin. Holding Shift for an arrow push keeps the window's displayed scale through that push and its coast, including boundary calculations (L31); releasing Shift does not end that coast's pin. The next ordinary push or drag clears it. Ctrl+arrows still resize (WK21), including with Shift held. Geometry/scale targets enter the desktop model; hints' visual declutter never enters motion coordinates. | implemented (headless) |
| WK20 | Keyboard pushes and drag coasts (L32) never bounce ordinary windows. At an exposed top/bottom workarea edge, motion stops with 100 logical pt of the live scaled content footprint visible and that axis's velocity zeroed (a footprint shorter than 100 pt stays wholly visible). At an exposed side, outward travel widgetizes once onto the matching rail when the scaled footprint first touches its inner boundary, or the workarea boundary if farther inward; WG22 morphs from the contact image. All app motion axes end at that handoff. Existing drops already beyond contact may move inward without docking; an outward push morphs from their existing image without snapping inward. Stationary drops are unchanged. WG1-ineligible windows stop at side contact without changing form. A touching output at the center's orthogonal coordinate permits passage when the workarea reaches the physical seam; crossing transfers the global center, velocity and existing focus. Gaps and reserved edges remain closed. WK21 resize recovery retains its fully contained padded bounds; existing widgets retain WK23. | implemented (headless) |
| WK21 | After mode entry, Ctrl+Right widens, Ctrl+Left narrows, Ctrl+Up grows height, Ctrl+Down shrinks height, with independent inertial size axes. Resizing keeps the window's center, zone and scale (L20) until its scaled footprint exceeds an exposed boundary, then pushes the center back inside the fully contained WP7 padded bounds (and outside exposed rails), within client pixel rounding, including asynchronous client commits. Sizes respect the app minimum and maximum and screen/workarea minus padding (integer size caps round down); an app minimum larger than that limit takes precedence. Movement and resize coasts can coexist. Ctrl+arrows consume input but do nothing for widgets. | implemented (headless) |
| WK22 | Alt release commits keyboard movement/resize and lets existing velocity coast to zero; it stops adding repeats. Esc while still in mode stops inertia and repeats at the current result and records the landing memory. It does not undo explicit arrow pushes or cycle placements; their geometry, size, output, form, scale choice and memories remain the user's result. A resized window keeps a short-lived center anchor for late client commits. Hint-only offsets separately ease to zero (WK13). The cancelled chord remains captured until Alt release. A later hold starts a new cycle from the current zone. | implemented (AMD test host headless, 2026-10-02) |
| WK23 | Widgets coast vertically along their current rail and stop at top/bottom workarea limits, keeping the widget inset. An arrow away from the attached rail undocks the widget into its window on the same side, using the usual widget-to-window morph and the arrow's velocity to coast into the periphery. This first undock coast stops at that side's inner periphery edge if its velocity would carry it across the center; it never reaches the opposite rail. Later ordinary pushes can move the window freely. An arrow toward the rail does nothing; Ctrl+arrows do nothing (WK21). Tab can select a widget without restoring it (WK10). Esc stops an active coast at its current rail or periphery landing; it does not undo that explicit arrow move (WK22). | implemented (AMD test host headless, 2026-10-02) |
| WK24 | `scottland/key_impulse` (924.76516 px/s) and `scottland/key_friction` (3375.209086 px/s²) control constant-deceleration keyboard movement and drag release coasts (L32). Independent `scottland/resize_impulse` (1928.766078 px/s) and `scottland/resize_friction` (8360.332425 px/s²) control inertial Ctrl+arrow resizing. `scottland/key_max_velocity` (6000 px/s) caps both. The Window mode tab edits each impulse/deceleration pair through a position-over-time graph (S14). Repeats use the keyboard's configured delay/rate, independently for held arrows, and stop on key/Alt release or cancel. Exact focused-surface claims precede arrows (KL7); quick Alt+arrow and Ctrl-first chords keep existing app/desktop routing. A pointer/touch move or resize takes over motion without enabling hints (L31). | implemented (headless) |
| WK25 | Hints follow the desktop's text size and interface font, as Vimarchy follows Omarchy's: the nominal minimum (72 px), maximum (132 px) and proportional size (0.34 of the window's shorter side) are multiplied by the text scaling factor (GTK's `text-scaling-factor`, which `omarchy display text size` sets on Omarchy), and the letters use the interface font (`font-name`'s family). When exposure needs it, WK31 can shrink a window hint to 48 px × text scale but never smaller. The color-scheme command records both in the palette file (`text_scale`, `font_family`) and follows changes live. | implemented (headless) |
| WK26 | In Window mode, every widget (the default card or a third-party widget, expanded or collapsed) has its hint outside its center-facing edge: right of a left-rail widget, left of a right-rail widget, vertically centered on its drawn frame. The circle overlaps by 15% of its diameter. For large text on short widgets, overlap reduces so the arc entering the widget spans at most the middle 60% of its height, leaving the upper inward count-badge corner clear. WK30/WK31 retain a consistent 48 px × desktop text scale circle; WK14 widget tint/dye/goo remain unchanged. The exterior circle has the same backing as every window hint, the theme background under a 21% hint-color tint, at WK42's one hint background opacity. (Superseded 2026-10-06: exterior circles were opaque by default while window circles kept a 21% hint-color fill; product owner: "having them different is a bug.") Colliding widget hints declutter with 6 logical px clearance; widgets move only vertically as a temporary visual transform and keep their horizontal attachment, while windows use WK31's exposure solver. Both the hints and widget frames stay vertically on screen; horizontal screen clamping takes precedence if an unusually wide widget leaves no room. Geometry, zone memories and rail attachment are never changed. Release/Esc clears the hints and restores temporary displacement. | implemented (headless) |
| WK27 | Window avoidance re-solves only after true window geometry, focus, stack order, widget placement or output changes and, during sustained changes, no more than once every 16 ms (Window-mode entry may request an immediate initial solve). This includes keyboard pushes, held arrows, inertial coasts and real pointer drags; outside Window mode it runs only when `scottland/window_avoidance_always` (or its alias) is enabled. True frames, displayed offsets, retained move ways and target offsets remain separate; a drawn transform never feeds model geometry, drag/drop geometry, memory or later solve frames. An explicitly dragged window's grabbed point stays under the pointer, including when its drawn frame has an avoidance offset. **Grabbing a shifted (peeking) window** keeps it exactly where it is drawn, and that becomes its real position: the grab folds its avoidance offset into its true geometry (the one exception to offsets being scene-only), so window, goo, halo and input agree for the whole drag and the drop lands where it was drawn. Every drag path does this (Super-drag, Super+Shift, halo, touch hold and halo touch, three-finger swipe, client move request), in the center zone too. Its zone does not change (P13): a peek that hangs its center past the zone edge commits only to that edge; its scale stays as drawn at the grab and then follows the drag as any drag does. Esc and its zone memory use the committed position. A touch hold on a peeking window keeps it where it is drawn until the hold resolves, so a lift grabs it there. A peeking window's halo is hit where it is drawn. Selecting it by tapping its hint in Window mode instead brings it to its true position (shift removed) as it is raised and focused. (product owner, 2026-10-04, peek-strip decision 9) When avoidance becomes inactive, every temporary offset eases to zero. | verified on AMD test host for geometry separation and ordinary drag/coast; grabbing a peeking window verified headless on ARM test host and AMD test host with real input (2026-10-04, below); not yet seen on a live screen |
| WK28 | Hint circles pop in when window mode starts (each once its placement has settled, WK41): each scales up from nothing with a short springy overshoot (and pops out quickly when the mode ends), and each circle has its own goo: it is a round goo source dyed its hint color, so it is part of the one liquid, joining the goo of the window or widget it touches (a widget's exterior hint visibly connects to the widget). With the goo off, circles get the fallback halo ring. Within the GO10 cost budget. (product owner, 2026-10-02) | implemented (headless); motion, shared liquid, fallback, reduced motion and paired GO10 checks below |
| WK29 | When a hint cycle (keyboard, window mode) moves a window to its next place, it comes to rest with a small elastic overshoot: an underdamped spring passes the target once in position and scale, then settles without wobble in 300 ms. `scottland/cycle_overshoot` is the peak percentage of the move (default 5.8%, range 0–10%; zero retains the original 260 ms position/180 ms scale motion). Geometry, zone, target scale and memories stay at the destination; drawn scale follows its own spring, never the intermediate position's zone. The live scaled content footprint is constrained to its output, including shared seams, without correcting existing off-screen memories or oversized endpoints; scale stays at least 5%. These limits may reduce overshoot. Keyboard widget opens use this window placement motion; widget morphs, rail glides, drops, drags, coasts and pointer/IPC opens retain their own motion. The cycle-overshoot setting is available through plugin metadata, `scottland-ctl` and the Window mode Settings tab. (product owner, 2026-10-02) | implemented (headless) |
| WK30 | Widgets' hint circles keep a consistent 48 logical px diameter (2/3 of WK5's ordinary 72 px minimum), multiplied by desktop text scale, independent of expanded/collapsed form or client dimensions (WK31). Pressing a widget's hint first selects the widget (like a window that isn't selected yet); only a further press cycles it (to the center, etc.). Supersedes widget behavior in WK6-WK11/WK26 where they differ. (product owner, 2026-10-02) | implemented (headless); motion, shared liquid, fallback, reduced motion and paired GO10 checks below |
| WK31 | In Window mode each ordinary window's hint is placed from the room WK13 found for it. **The frontmost window** (nothing covers it) gets its hint at the exact center of its on-screen part, at its proportional size (WK5/WK25), with no search and no avoidance for it (product owner, 2026-10-04). "Nothing covers it" is strict: no window or widget in front overlaps its on-screen part at all, so it also holds for a rear window nothing overlaps, and for a covered window whose move left it uncovered; raising a covered window centers its hint. **A covered window** with hint room (rungs full or minimum): the room is grown to a maximal free rectangle (left, right, up, down, each to the nearest obstacle, its own edge or the screen edge) and the hint sits at its center, as large as fits up to the full size and never below the 48 pt × text-scale minimum. **No hint room inside its limits** (strip rung; decision 5): the minimum hint is centered on the visible strip and overlaps the front window's edge (on screen). **No room at all** (`no_room`): the minimum hint at the window's center, on screen: hint only. Strip and no-room hints that would land on a hint in front of them slide along their strip (no-room: along the screen's shorter axis) the least distance that clears every hint already placed, 6 px apart after the WK28 pop; if none clears, they stay. Front hints never move for rear ones, and hints draw in window stacking order, so a front window's centered hint is never covered. A hint appears once the offsets it depends on have settled. The the daily machine engram case (2026-10-04: a window at the top covered except a sliver along its top got its hint near its center under the front window) is a regression in `tests/peek-unit.cpp` and `tests/peek-strip-test.py`: it gets room when its zone allows, and otherwise its hint sits on the sliver over the front window's edge. Hints use the room their own window shows, never exterior attachment; only widgets use WK26 exterior hints. Geometry, zone, scale and memories do not change (except that a grab commits a shifted window's offset as its position, WK27). | implemented; verified on the ARM test machine with real input (`tests/peek-strip-test.sh` B, E, F; `tests/hint-front-center-test.sh` 28 checks), 2026-10-04 |
| WK32 | Quick Alt+Tab previews the next center-zone window in MRU order; Alt+Shift+Tab previews the previous, and further Tab presses while holding Alt keep stepping. Releasing Alt focuses and raises the preview. The small, click-through preview names the next window and its place in the cycle, or says there are no center windows. With one center window it previews that same window; with none, focus stays as it was. Side windows and widgets never enter the list. This owns Wayfire switcher's former bindings and is reserved from Omarchy imports (O5). Once window mode has opened, Tab instead retains WK10 hint order. Tenets 2 and 3 choose the brief visible preview and immediate, no-op empty behavior. | implemented (headless) |
| WK33 | Each completed hint press that acts on a window or widget briefly pulses its hint-color tint over that representation, peaking quickly and fading within about 220 ms. Repeated acting presses pulse again. The flash is visual only: it does not alter focus, zone, scale, memory, or input routing. Tenet 2 gives immediate feedback for the chosen hint. | implemented (headless) |
| WK34 | In window mode, the hint press that first selects an unselected collapsed widget also expands it for a five-second peek; collapsed intent and placement stay unchanged, and it collapses again at expiry unless another peek trigger is active. A further hint press during the peek follows WK30's center-first cycle and restores the app window to center, even within WK15's double-tap interval; this ends the peek. Tab selection keeps WK10 behavior; hint circles remain click-through (WK4). Tenets 2 and 3 make a minimized widget recognizable briefly while preserving its stored place. Since WG16's revision (2026-10-04) Window mode shows every collapsed widget expanded anyway; this peek now matters for the seconds after Alt is released. | implemented (AMD test host headless, 2026-10-03) |
| WK35 | Holding the hint of the focused window (past a hold delay, proposed 500 ms, a setting) solos it: it goes to the center and the other center windows go to the periphery, which spreads (docs/spread.md; spread's keyboard solo). It commits outright, no undo (P5). A tap keeps today's behavior (WK15 double-tap, WK6 slow repeats); key auto-repeat never counts as a hold or a repeat (WK16). (2026-10-03; focused-window condition 2026-10-04) For the focused window only, its hint press acts on key release instead of key-down, so a hold doesn't first move the window one step: a tap still acts (on release), a hold solos it. Unfocused windows keep acting on key-down. (2026-10-04) Touchpad trigger (2026-10-04): a three-finger hold on the focused window solos it, matching WK36's three-finger hold on an unfocused window. Also (2026-10-04): Super + double-tap-and-hold on the touchpad, held still for the hold delay instead of dragged (Super + double-tap-drag moves a window), solos the focused window and pairs an unfocused one (WK36); implemented in this 0.4 source composition, with exact-head checks pending. | current 0.4 Hold Forms candidate; focused checks pending |
| WK36 | Entering pairing preserves each window's saved peripheral position: "going into pairing mode does NOT overwrite a window's saved position in the periphery." (product owner, 2026-10-06; WP1.) Pairing makes both windows fully opaque, once: "when paired neither of the paired windows is translucent, like a one-time override. dragging the window or otherwise repositioning it/manipulating it doesn't continue this lock." (product owner, 2026-10-06; A14.) Pairing: holding the hint of an unfocused window pairs it with the focused window: the two are placed side by side. Window sizes are preserved: they are never resized and never scaled up. If both fit side by side at their own size they stay at 100%; only if they don't fit are they scaled down, together, just enough to fit, going edge-to-edge across the screen only when necessary. When scaling is needed, both get roughly the same magnification (the larger window takes the larger share), best effort, rather than 50/50. The other windows already in the center stay where they are; window avoidance makes them peek out (above and below the pair) rather than sending them to the periphery, since the pair may span the screen. Nothing is locked afterwards: dragging, soloing and every other behavior work normally on either window. Tenet 4 exception: pairing is an explicit request, so scaling center windows down to fit the pair is a concession the user grants. Order: the two keep their current left/right order (whichever is further left now goes left; P1). Placement: both windows vertically centered on the screen's horizontal center line, the pair centered horizontally on the screen as a unit, with a halo-sized gap between them that is the first thing given up when space is tight (P7). (product owner, 2026-10-04) Touchpad trigger (product owner, 2026-10-04): a three-finger hold on an unfocused window (fingers down and still, within a small wobble, for the hold delay, without clicking or dragging) pairs it with the focused window, exactly as the hint hold does; a three-finger drag (L23) or click (L24) that starts moving or clicking first keeps its current meaning. | implemented: hint hold (the two test machines, headless, real stipc keys) and three-finger hold (the ARM test machine, headless, virtual touchpad emitting libinput's hold/swipe/button events), 2026-10-04; peripheral-memory preservation verified 2026-10-06 (17/0); opaque once verified by pixels 2026-10-06 (35/0, `tests/pairing-opaque-test.sh`); not yet seen on a physical screen or real touchpad |
| WK37 | *(Superseded 2026-10-07 by WK14's tint layer: the user asked to "turn off the extra window border strokes". A covered window is marked only by its tint over its whole extent, drawn above the windows in front of it; there is no outline, and no occlusion measurement is needed for it.)* Was: In Window mode, a window that is mostly occluded (less than half of its on-screen area visible: `hint_outline_visible_fraction` = 0.5 in `hint-style.hpp`) also gets an opaque outline in its hint color, 2 logical px (`hint_outline_width`), following its drawn rounded frame, antialiased at the output's device pixels (also on scaled outputs). The outlines draw in the overlay layer above all windows, like the hint overlay, so nothing occludes them: they sit in front of every window and of overlay surfaces already shown (e.g. Scottland Settings), with only the hint circles and press flashes above them. Its full extent and identity show through what covers it; only the ring is drawn, so front windows' content shows inside it. Occlusion is measured only in Window mode (not for always-on avoidance outside it), after each avoidance solve has finished an output (only on layout changes, WK27), from the solver's own front-to-back frames at their settled avoidance targets, with widgets in front counting as cover: an exact sweep over the covering rectangles, no per-frame work. The pass shares the solve's 2 ms deadline (P8): if the deadline is reached it stops and resumes on the next tick (until then the previous measurements stand); a layout change restarts it. Only the on-screen part counts; widgets and fullscreen windows get none. Alt release and Esc clear the outlines with the hints. (product owner, 2026-10-04; overlay layer above all windows, same day) | superseded by the 2026-10-07 tint-layer ruling; stroke source removed; tint pixel acceptance remains pending |
| WK38 | The Window-mode hint-color tint on windows and widget cards (WK14's tint layer) has a live strength setting, `scottland/window_mode_tint` (0–100%, default 17.5%), separate from WK42 hint-background opacity. It applies to every tint, including fullscreen windows, while hints are showing; zero turns it off. Hint circles, letters, backgrounds, goo dye and press flashes are unaffected, and hint colors retain the 7% contrast basis as the setting moves. The live "Hint color overlay" slider remains in Window mode Settings, above and untinted by the tint layer. | current 0.3 integration candidate; author checks pending |
| WK39 | Holding a complete hint's final key, without releasing it, for `scottland/window_hold_delay` ms (default 500, range 1–3000; Settings “Hold a hint”) is a hint hold, timed from the physical press (the input event's timestamp, the same clock WK15 uses). An unfocused window's or widget's press still acts immediately on key-down (WK6), and holding it pairs (WK36) with the window that had focus before the press. The focused window's press acts on key release instead (WK35, product owner ruling 2026-10-04): a tap acts when released, and a hold is WK35's solo (docs/spread.md). Releasing the key first is a tap. Key auto-repeat neither counts nor restarts the hold (WK16). Any other key press (another hint, Tab, an arrow, F4, Space, or Backslash) or Alt release ends the hold; a focused window's press still waiting for release acts first, as the tap it was. Esc ends the hold and drops a waiting focused press. A press that completed a double-tap acts at once and never becomes a hold, and after a hold the next press of that hint is not its double-tap. (product owner, 2026-10-03/04, WK35/WK36) **Hold forms** (2026-10-04: every gesture that drags a window has one): Super + press (and Super + Shift + press), Super + double-tap-and-hold (a touchpad's tap-and-drag, which arrives as the same press), holding the halo, three fingers on a touchpad, and a touchpad, mouse, or tablet BTN_MIDDLE press, each held still for the same delay instead of dragged, solo the focused window or pair an unfocused one with the window focused before the gesture. Still means within 12 logical px of where it began; until the hold fires the drag shows live as every drag does (L8), and when it fires the window is drawn back at its true place and scale, since it never really moved; moving past the 12 px first is an ordinary drag (L23, A5), and letting go first is a click. **A fired pointer, touchpad, mouse BTN_MIDDLE, or tablet BTN_MIDDLE hold is an offer, an audition** (2026-10-05) while its owning button or fingers stay down: the solo or pair is shown as a preview on the presentation layer (no true geometry, zone, memory or pin changes); for a touchpad, mouse, or tablet BTN_MIDDLE hold, the original client receives no middle press or release and another device cannot take over the offer. The touchpad clickfinger middle button keeps its quick-click, center-resize, and hold forms even when touchpad_gestures disables three-finger gestures. When the two are on different screens the pair forms on the held window's screen and the focused window is shown joining it there (2026-10-05; the hint hold pairs on the focused window's screen, WK36 decisions). Letting go without starting to drag commits it, each window gliding from its preview. Starting to drag, which is moving beyond `scottland/solo_audition_hotspot` (default 28 pt) from where the hold fired (2026-10-05), cancels it: every window eases back to exactly where it is, the held window returns under the pointer, and the gesture carries on as the ordinary window drag. The pointer may not be over the held window's preview meanwhile; nothing really moved. Esc cancels it and the drag. The hint-key hold stays an outright commit. Touchscreen drags keep their long press (L25). **Hold ring** (2026-10-04, after Vimarchy's held hint): while any hold is in progress a stroked arc, 4 px with round caps, waits 100 ms and then fills clockwise from the top at a constant rate, complete exactly when the hold fires; it vanishes at once when the hold is cancelled (release, movement past the wobble, another key) and stays complete for 250 ms after it fires. A hint hold's ring surrounds that hint's badge (6 px outside it) in the hint color; every pointer and touchpad hold draws it at the pointer (radius 22 px), in the target's hint color while hints show and the accent color otherwise. Reduced motion shows the whole ring, unanimated, once the pause has passed. (2026-10-03/04, WK35/WK36) | Touchpad R5 hold and L24 resize source/test candidate; exact-head review and required hosted checks pending; compositor and physical-device behavior not accepted |
| WK40 | **Super+arrows navigate** (product owner, 2026-10-05): Super+Left/Right/Up/Down focus and raise the neighboring window or widget in that direction; rail widgets are targets like any window, judged by where they appear, with no skip rules beyond what that needs (same day). **The rule:** the neighbor to the right is, of the windows and widgets whose drawn center is right of the focused one's drawn center, the one whose center is nearest (straight-line distance); likewise left, up and down. With none, nothing happens. Drawn means as shown: zone scale and any peek offset applied, full-screen windows at their full-screen bounds, all screens in one layout coordinate space. **Choices not ruled by the user** (made to keep it working; listed for review): exactly equal distances go to the one in front; a center exactly on the focused one's is on no side, so such windows are ordered by id (opening order) instead, Right/Down reaching later ones and Left/Up earlier ones, so none is unreachable; with nothing focused it starts from the active screen's center; one step per press (no auto-repeat); targets are every window and widget not minimized and not slid away: a Wayfire-minimized window, the app window a widget stands in for, and widgets slid away (Super+M hidden mode, or set aside while a window is full screen) are not targets, nor are desktop-role surfaces, but a window merely covered by another (even by a full-screen window) still is. Focus and raise are the ordinary ones (as WK32's commit), so existing focus and peek rules apply (WK13); keyboard focus follows; the pointer is never moved or held (P8). The keys are `scottland/navigate_left`, `navigate_right`, `navigate_up`, `navigate_down` (default Super+arrows), which Wayfire's stock grid snapping no longer binds (its keypad slots stay); Ctrl+Super+arrows are unchanged. The Omarchy import reports Omarchy's Super+arrow focus shortcuts as displaced by this feature (O5, O20). | implemented; revised unit checks 17/0, real-input layout suite 61/0 and two-output suite 7/0 on the test machine (2026-10-05); not yet seen on a physical screen |
| WK41 | **Hints appear only once settled** (product owner, 2026-10-05). On Window-mode entry each circle waits for its current placement result and the motion of its own placement dependencies. Window hints depend on themselves and foreground windows/widgets on their output; widget declutter depends on anchors on that output, so a widget circle also waits for the windows there to stop moving. A view that is not drawn (minimized, or a widget slid away) is behind everything: it is no window's obstacle or cover. Completed front-window results remain usable while unrelated rear windows or another output change. A hint does not wait for other outputs to finish a pass, and a change to one output's own inputs (zone widths, work area, its live state) requests a solve by itself. The hint tick continues until pending circles can appear. Existing removal behavior remains. The wait is bounded: one window or widget whose avoidance offset never settles must not hide all window hints (the user's case, 2026-10-06). A grabbed window (a touch hold or a drag) stays where it is drawn and holds no hint back; an offset that has not settled within the time its ease needs (its distance at the automatic speed limit, plus one second for the closing tail and an early retarget) stops holding hints back, its own included. | prior integration-tree checks; exact main-based WK41 acceptance result pending |
| WK42 | One “Hint background opacity” setting (`scottland/hint_background_opacity`, 0–100%, default 80) sets the opacity of the background behind hint letters, the same value for window hints and exterior widget hints (WK26), live even while hints are showing. It is absolute: 100% is a solid backing, 0% is no backing. Every hint has the same backing, the theme background under a 21% hint-color tint (the color hint letters are chosen to contrast with; at low values whatever lies beneath shows through, so over wallpaper widget letter contrast depends on the setting), and one default. Letter foreground, fallback hint rims, window/card tint and opacity, goo and hint geometry are unchanged. The Window mode Settings row supports Save, Cancel and Defaults (S23). (product owner, 2026-10-06: there should be a settings slider for opacity of the background behind hint letters; then "why does 100% mean 21% that makes no sense" and "it should set both. having them different is a bug." Supersedes the first version, which scaled each kind's own fill so 100% kept a 21% fill on window hints and an opaque one on widget hints. The 21% default and absence of a contrast floor were confirmed in the 10-07 ruling.) | prior integration-tree checks; exact main-based WK42 acceptance result pending |
| WK43 | Outside the filter editor, plain Backslash in Window mode gathers every output once and keeps Window mode active. The press is consumed and repeats do not gather again; Ctrl, Shift or Super with Backslash does nothing. Outside Window mode both keys keep their usual routes, so quick Alt+Space remains the application chord (WK1). A focused-surface claim still wins (KL7), and Backslash ends a hint hold so a pending focused-window press acts as a tap first (WK39). Gather does not select, focus, stack, cycle or change widget state; each output commits independently, with requests serialized with solo and other Gather presses. Plain Space opens the filter editor. Ctrl, Shift or Super with Space does nothing. Return and keypad Enter also open it. Gather uses the physical Backslash key even on layouts where that position prints another character. While editing, Space and Backslash enter text and Return commits the query. | Source implemented; acceptance pending |
| WP1 | Each open window remembers independent center, left/right periphery, and left/right rail positions. Centers are normalized to screen dimensions and applied to the destination screen, including when a widget moved to a screen with a different scale. Initial placement, real drag drops, finished keyboard coasts, and cycle placements establish memories; visual animation does not. Entering pairing does not overwrite a saved peripheral position (product owner, 2026-10-06; WK36): a fitted pair placement is not a peripheral visit, including when departure by the existing zone cycle remembers its source. An ordinary subsequent real drop still establishes its own memory. Closing forgets the record; a marked Scottland reload hands it to the new plugin in the atomic desktop model handover. Each zone memory also keeps the window's scale pin there, if the user set one (Shift-drag, L31): returning to that zone by cycling restores both the remembered position and that pinned scale; with no pin the zone's normal scale applies. Only the periphery memories keep a pin; the center and rails never do (see Decisions). (product owner, 2026-10-04) | implemented (the test machine, headless, 2026-10-04) |
| WP2 | A remembered destination wins exactly, even when occupied. Only pixel rounding is applied. This is predictable placement, not automatic rearrangement of existing windows. | implemented (headless) |
| WP3 | Side choice uses the most recently visited side with a periphery or rail memory. With neither, choose the side with the largest contiguous free opening (blocked intervals are unioned); when openings differ by no more than 5% of screen height, choose the nearer side. Exact horizontal ties choose right. | implemented (headless) |
| WP4 | Without a memory, use the pure `place_rectangle` routine: minimize summed rectangle intersection area inside the destination region, then prefer the spot nearest the current center. Within 1% of the incoming rectangle's area counts as about equal. Side-zone ties prefer nearby vertical positions. An unremembered periphery destination goes as close to the center as possible while overlapping the center as little as possible (product owner, 2026-10-04): its center goes past the point where the zone scale has visibly fallen (5% when available, otherwise halfway toward the rail scale), so it reads as the periphery (WP8), and at most a quarter of its scaled width may hang into the center zone, never its middle point over the line with half of it in the center; where that doesn't fit on screen with its WP7 padding, as far out as fits. From that innermost spot, contention (this routine) keeps it off center windows and any others, so it hangs into the center zone only where that covers no window, and otherwise lands nearest the center, re-evaluating its natural scaled footprint at the landing position. Best effort when space is tight. A remembered spot remains exact (WP2). Rail placement is refined to the actual widget footprint when it maps. | implemented (AMD test host headless, 2026-10-04) |
| WP5 | Explicit zone cycling, card opens and presenting a side window clear the current Shift scale pin, but a zone's remembered pin (WP1) is restored when the window returns to that zone. Center destinations keep the original window size and are at 100%, except a remembered center spot in the softness band just past the center zone's edge (WP8), which returns at its own zone scale there, between 95% and 100% (the scale the user left it at). A cycle's drawn scale target is computed from its destination center, after pixel rounding, before the geometry transaction commits, so the final displayed scale matches that zone (on a steep scale curve, half a pixel shows); later old-geometry notifications cannot retarget the cycle. Oversized content stays full size. WG17 card clicks use the same placement routine: remembered center first, otherwise the nearest least-overlapping center spot rather than unconditional screen-middle placement. Presenting a side window uses it too (L30). A restored pin is also the cycle's drawn scale target, so the window lands at the pin with no jump. | implemented (AMD test host headless, 2026-10-04) |
| WP8 | A zone memory belongs to the zone the window reads as, and a cycle starts from it: a side spot just past the center zone's edge, where an unpinned window still shows at full scale (its zone scale above the WP4 threshold: 95%, or halfway to the rail's scale on a curve with less range), is the center's, so dropping a periphery window there doesn't replace its periphery memory, and its next cycle goes to that memory. A remembered spot counts only while it still reads as its zone at the current zone settings; otherwise the cycle places the window afresh (WP4), with no pin. A Shift-pinned window anywhere in the side zone is a periphery window with its pin, even pinned at full size (L31: moving it aside at 100% is what Shift is mostly for). A center spot of this kind returns at the scale it has there (between that threshold and 100%; WP5); one inside the center zone is 100%. (product owner, 2026-10-04: a window dragged from the periphery back to the center then cycled between two center spots and a widget.) | implemented (AMD test host headless, 2026-10-04) |
| WP6 | The placement routine and force solver have no Wayfire dependencies and have standalone unit tests. The placement routine is reusable for any rectangle/region contention; it never resizes an incoming rectangle or moves obstacles. | implemented (headless) |
| WP7 | Windows Scottland places (zone cycling, card opens: the placement routine) keep off the screen's edges by the halo's width plus 5 pt (about 16 pt), in each dimension where the window fits; one larger than the screen in a dimension is not padded there. Widgets keep their own, wider rail inset. Remembered spots (WP2) and the user's own drops are kept exactly. | implemented (headless) |

## Pairing (WK36) and hint holds (WK39)

`pairing.*` holds the pure fit (`fit_pair`); `alt-mode.*` detects holds from press and release
timestamps (the bridge's one-shot timer asks it at the delay); `pair_windows` in
`windowing-bridge.hpp` applies the result. `tests/pairing-unit.sh` covers both pure parts;
`tests/pairing-test.sh` drives real stipc keys in isolated headless sessions, one and two outputs.

**Fit.** With `W` the usable width and the two windows' widths `l` and `r` (never resized):

| Room | Result |
|---|---|
| `l + r + gap + 2·padding ≤ W` | 100%, halo gap, centered |
| `l + r + 2·padding ≤ W` | 100%, the gap shrinks (P7: it gives way first) |
| `l + r ≤ W` | 100%, no gap, the WP7 edge padding gives way |
| otherwise | both at `W / (l + r)`, edge to edge, no gap |

One shared factor gives both the same magnification, so the larger window keeps the larger share.
Scale never goes below 5% (WK29's minimum); beyond that the pair overflows both edges equally.
The gap is one halo thickness (`scottland::HALO`, 10.7 pt; `PAIR_GAP`). With the goo, the two
halos meet across it, so the pair reads as one liquid unit; the padding is WP7's `HALO + 5`.

**Decisions at unspecified edges.**

- *Which window is "focused"* (tenet 2, WK6): the one with focus before the press, because the
  press itself selects and focuses the held window. After pairing the held window stays selected
  and focused; both are raised above the other windows, the held one on top.
- *Heights* (tenet 4): only width decides the scale. A window taller than the usable area stays
  full size, centered on the center line and overflowing equally, as WP5/WP7 already keep
  oversized windows full size. Scaling it further would be a concession pairing didn't ask for.
- *Screen* (tenet 3): "the screen" is an output's work area, so panels don't count and the center
  line is the usable area's. With several outputs a hint hold pairs on the focused window's
  output and the held window moves there (2026-10-05: "the window with the hint you're
  manipulating can move to the screen where the windows you choose to pair with exists"); a
  pointer or touchpad hold pairs on the held window's output and the focused window moves there
  (2026-10-05: "if you hold down on an unfocused window in another screen the focused
  window moves to that screen to audition a pair with that window"). Left/right order compares
  global layout positions (P1), so the window on the output to the left goes left.
- *Zone scaling afterwards* (tenet 4 exception, L31): both windows keep the pair's scale through
  an ordinary scale pin, also at 100%, so a pair wider than the center zone is not shrunk by the
  periphery's scale where its centers land. Nothing is locked: the pin is the one Shift-drag
  sets, so the next drag, arrow push or cycle clears it and zone scaling returns (WK19, WP5).
  A fitted pairing position preserves the window's saved peripheral position (WP1;
  product owner, 2026-10-06).
- *Widgets* (tenet 3: to look at something you bring it to the center): a widget, held or focused,
  joins as its app window, opened from the rail with its usual grow into its pair spot (WG17).
  Its first press still selects it (and peeks a collapsed one, WK34).
- *Esc or Alt release during the hold* (tenet 3, WK22): cancel the pairing; the press's selection
  stays, as explicit actions do. Once the hold has acted, Esc does not undo it (P5: a key request
  commits).
- *Full screen* (WK12): a fullscreen member leaves full screen first and the pair uses its
  restored size (retried every 100 ms, for up to 1 s).
- *Nothing focused*: the hold does nothing beyond the press's selection, and logs that it declined.
- *Other windows* (P2, P12): they stay exactly where they are; window avoidance makes the ones the
  pair covers peek out. The pair members get no special status in window avoidance: like any
  window, one that something later covers peeks (WK13; product owner, 2026-10-05).
- *Focused hold (WK35)*: the product owner decided (2026-10-04) that the focused window's press acts on
  release, so a hold solos it without first moving it one step (the solo: docs/spread.md,
  "Spread and solo"). A press still waiting for release acts as
  a tap when another key arrives or Alt is released first (tenet 2: a rolled key is still the
  tap the user typed); Esc drops it, as Esc cancels.
- *Three-finger hold* (WK35/WK36 touchpad trigger): libinput reports three still fingers as a hold
  gesture and ends it, cancelled, once they move or click. Resting fingers jitter on real
  hardware, so libinput may cancel its hold and report a swipe while the fingers barely move;
  the hold was reported to do nothing and leave no trace. So a three-finger swipe is itself a hold form:
  one that stays within the 12 px wobble for the hold delay acts, timed from the earlier hold's
  start when the same touchpad's cancelled hold turned into it (within 300 ms), and a swipe with
  no hold gesture at all counts too. A libinput hold that ends lifted, a swipe past the wobble (L23) or a
  three-finger click (L24) that starts first ends it. After a hold has acted, moving the
  fingers is an ordinary L23 drag. It works with or without Window mode (no keys involved). The
  window is the one under the pointer; on a widget card it pairs the card's app, as the hint
  does. The partner is the window focused when the fingers landed. The gesture still reaches the
  app under it (apps use holds to stop kinetic scrolling). Two- and four-finger holds do nothing.
  Tests drive a test-only virtual touchpad (`scottland/test-touchpad`, refused outside test
  sessions) whose wlroots device emits the same hold, swipe and button events libinput's backend
  does, so they take Wayfire's real input path.
- *Hold forms of the drag gestures* (WK39; 2026-10-04). They share one watcher in the
  drag-start path, so they do not depend on libinput's hold gestures. The partner is the window
  focused when the button went down (before the press focuses its window) or when the fingers
  landed. A press on the same window within 400 ms of a completed tap on it continues that
  gesture: a touchpad's tap-and-drag and a double-click-and-hold begin with a click that already
  focused the window, so they keep the partner from before the first tap and still pair (tenet 2:
  the same gesture means the same thing however it starts). Only straight after the tap: any
  other press in between, a focus that moved on, or an Esc-cancelled tap ends the chain, and the
  press takes the window focused at that press as its partner. With nothing focused there is no hold
  form; the press is an ordinary drag. The wobble is 12 logical px, just over a halo's width
  (hands and resting fingers wander). Until the hold fires the drag is live as every drag is
  (L8: the grabbed point stays under the pointer from the first motion), so a drag never starts
  late. When it fires, nothing of the drag survives: the window is drawn back at its true place
  and scale (it never really moved, so it returns by at most the wobble), and any rail morph or
  rail room the wobble began ends. A hold that fires makes an offer (below); taking it ends the
  drag without committing anything the drag drew (no drop: no coast, rail or memory), and the
  window keeps the scale pin it had before the drag.
- *Hold offers* (2026-10-05). When a hold fires, its drag is suspended, not ended: the
  window is drawn where it really is, while the grab keeps delivering motion, release and Esc
  through the drag. The preview eases in over 240 ms (snaps with reduced motion);
  the pair's places come from the same fit the pair uses (`plan_pair`), the solo's from the same
  solve a key solo runs. The preview is the whole result (P5, the 10-05 ruling): a widget is
  shown as the app it represents, its card morphing (WG22's morph) into the app's image at the
  app's destination and scale, and on taking the offer the app opens exactly there with no
  grow; the focused window joining the held one from another screen is shown on that screen
  (it is drawn in front of everything in layout coordinates for the offer, as the suspended
  drag draws the held window; each screen otherwise draws only its own windows). Nothing true
  changes until it is taken.
  The hotspot is measured from the pointer when the hold fired, so moving past the wobble but
  within the hotspot still takes it. The hint-key hold is intentional and stays an outright
  commit; a pointer hold is an audition because the user may just be thinking about where to
  move the window (2026-10-05). Cancelling resumes the drag with the
  window rejoining the pointer at its original grab point. A three-finger hold that libinput reports as a hold fires
  into a suspended three-finger drag: lifting the fingers takes the offer, moving them becomes
  the swipe that measures the start of the drag (L23 after it). Only the owner acts on an offer: the
  pointer device whose button started it (its release), or the touchpad whose three fingers
  did (their lift, their swipe); another device, or a gesture with another finger count, is
  ignored. Nothing is taken without a real release or lift: if libinput cancels the owning hold
  and no swipe from those fingers follows within 300 ms, or their swipe ends cancelled, the
  gesture was abandoned, so the offer is refused and the drag ends where the window is. Esc
  refuses an offer, and cancels a three-finger hold that has not fired yet.
- *Three fingers on real hardware.* Three-finger holds were intermittent, which fits
  jitter: libinput starts a swipe only after the fingers moved a little, and its swipe deltas
  are accelerated. So a swipe within the wobble is a hold too, and a swipe that follows a
  cancelled libinput hold on the same touchpad within 300 ms continues it. The wobble stays
  12 px, as for a pointer: a deliberate slow drag moves on past it and stays a drag. Fingers
  that wander less than 12 px for the whole hold delay are a hold even though the window
  followed them (L8), and it returns to its true place when the hold fires. The info log shows each touchpad hold and
  swipe (fingers, outcome, travel, time), so a remaining miss on real hardware shows its cause. The halo is included as the move handle (A5); its
  corners resize and its close dot closes, so they have none. Touchscreen drags keep their
  long press (L25): on a touchscreen, holding still is how a drag starts. Every touchpad hold or
  swipe begin and end, and every hold form's start, cancel (with travel and time) and outcome,
  is logged at info level, so a live log shows what a real touchpad sends.
- *Hold ring* (WK39): at the pointer for every pointer and touchpad hold, not around the window's
  badge, because the hand and the eyes are at the pointer and the badge may be far away, covered,
  or not shown outside Window mode. A live drag draws its window in front of the whole scene, so
  that ring is drawn there too, after it. It starts from the press's own time (a hold libinput
  hands to a swipe keeps its ring), ticks only while a hold is in progress, and is one shader quad
  (dots without GLES), so it costs nothing measurable otherwise (P8). Firing shows it complete for
  250 ms, so the completion is visible; a cancel removes it at once.
- *Pairing needs the first press* (WK6): only a hold that starts on an unfocused window pairs.
  A tap focuses that window, so holding it next is a hold on the focused window, which is
  WK35's solo.
- *A Shift-pinned window* (L31): pairing replaces its pin with the pair's scale, so a window the
  user had pinned small is shown at the pair's scale (never above 100%). Pairing is the newer
  explicit request.
- *Zone memory* (WP1): entering pairing preserves each window's saved peripheral position
  (product owner, 2026-10-06). A fitted pair spot in a side zone does not replace that memory;
  a later ordinary move can establish a new peripheral spot.
 - *Opaque once* (A14; product owner, 2026-10-06): pairing sets both windows fully opaque, whatever
  their zone, focus or Window mode would give them. Opacity is recomputed on every focus change,
  Window mode entry and exit and setting change, so a literal one-time set would be undone the
  moment Alt is released after a hint hold. "Once" is therefore kept by the pair's existing
  placement record (the one WP1 uses), not a new flag: a window is opaque while it is still
  exactly where pairing put it, at the pair's scale, on the same output, and not being dragged.
  Moving, resizing, rescaling, cycling or dragging it returns it to its natural opacity, and
  that window only: its partner stays opaque until it is manipulated too (the user's words are
  about "the window" that is dragged). Selecting or focusing a paired window does not move it,
  so it stays opaque. An Esc that returns a dragged window to its pair spot (L27) restores it
  as it was, opaque included.
- *Double-tap compatibility*: holds share the `release(char, time)` entry point and the event
  clock with the release-timed double-tap (WK15, merged from `double-tap-fix`), and a hold clears
  double-tap recognition, so its release never starts a repeat. A near-hold (450 ms, released)
  followed by a quick press is therefore a double-tap to the rail, as WK15 says.
- *Avoidance after a glide* (WK13, P12): a cycle or pair glide moves only the drawn frame, so its
  end raises no geometry signal. Each finished glide now requests one avoidance solve on the
  settled frames; before this, a window the pair had just covered kept its pre-pair result (no
  offset) until Window mode was entered again. The same cause hid a cycled window's own hint:
  the hint refresh ticks only while something it tracks animates, a cycle's first refresh still
  sees the window drawn at its old place, and nothing refreshed after its glide, so the hint
  stayed where the window had been (the product owner's report on `2bf738e`, 2026-10-04).

**Verification (AMD test host, isolated headless sessions, 2026-10-04).** Second round, after
Fable's review, on the merge of `double-tap-fix` (`7f6c3e5`) and main:

| Suite | Result |
|---|---|
| `tests/pairing-unit.sh` (fit regimes, 20,000 random pairs; holds, focused release timing, Esc/another key/Alt release, remaining-time re-arm) | 51 passed |
| `tests/windowing-unit.sh` (with `double-tap-fix`'s release-timed cases) | 186 passed |
| `tests/pairing-test.sh`, one 1600×1000 output, real stipc keys | 70 passed |
| `tests/pairing-test.sh`, two outputs (1600×1000 + 1280×800) | 17 passed |
| `tests/window-double-tap-test.sh` (`double-tap-fix`'s human-timing suite) | 57 passed (same as on `7f6c3e5`) |
| windowing end-to-end / key layers / widget hints / cycle overshoot | 102 / 59 / 228 / 79 passed |
| window-avoidance calm | 18 passed |
| settings coverage | passed |

The real-input suite now covers: a third window wholly inside the pair's footprint getting a
real offset within the same hold, part of it visible and its badge on that part (finding 1);
exact size preservation in every case; the gap-shrinks and padding-gives-way regimes with
exact-size GTK clients; a scaled pair edge to edge, then an inward arrow push and a real
Super+drag each clearing the pin; an unfocused hint focused while still held; Esc and Alt
release mid-hold with the focus checked through `window-rules/get-focused-view`; the focused
window's tap moving only on release and its hold moving nothing; a 450 ms near-hold then a quick
press going to the rail for both a focused and an unfocused window; a held widget and a focused
widget partner opening into the pair; a full-screen partner leaving full screen at its restored
size; a window taller than the screen; and on two outputs, scaled pairs in both directions.

Correction to the first round: its "an arrow push clears the pair scale" check pushed the right
window outward at the screen's edge, which docks it (WK20), so the check passed on a widget.
The push is now inward and asserts the window stays a window. The first round's peek check
accepted "offset or visible badge" and its third window overhung the pair, so it did not test
finding 1.

Flaky on this loaded shared machine, and not reproduced on rerun: one `window-double-tap` run
stopped at its own fixture-focus assertion before any key of that case (57/57 on rerun), and one
calm run failed 3 drag-geometry checks (18/18 on rerun; unmodified main failed its search-budget
check in the same comparison). Settings help fails its border-drag slider checks on this machine
with and without this branch (6 here; 9 on unmodified main earlier); nothing in Settings changed
in this round. No physical screen was used.

**Third round: three-finger hold and quiet-machine checks (ARM test host, aarch64 Asahi, isolated
headless sessions, 2026-10-04),** on the merge with main `7076f78`:

| Suite | Result |
|---|---|
| `tests/pairing-unit.sh` / `tests/windowing-unit.sh` | 51 / 223 passed |
| `tests/pairing-test.sh`, one output (now with 19 three-finger checks) | 89 passed |
| `tests/pairing-test.sh`, two outputs | 17 passed |
| `tests/window-double-tap-test.sh`, run to completion | 57 passed (main: 57) |
| windowing end-to-end / key layers / widget hints / cycle overshoot / live drag (L23) | 102 / 59 / 228 / 79 / 11 passed |
| Retired widget-morph suite (historical) | 267 passed, 3 goo frame-following failures (main on ARM test host: 4 of the same) |
| window-avoidance calm | 13 passed, 3 drag-geometry failures (main on ARM test host: the same 3) |

The three-finger checks drive the test-only virtual touchpad with libinput's sequences: still
fingers past the delay pair an unfocused window (sizes, order, scale, focus), also on a widget
card; lifted early, nothing; moving first is an L23 drag that pairs nothing; a three-finger click
first (with or without libinput ending the hold first) stays an L24 middle click; the focused
window solos it (docs/spread.md); two fingers do nothing; after a hold, moving
fingers still drag. One earlier double-tap run on ARM test host failed one 150 ms two-letter case and
did not reproduce in two later complete runs.

Main-loop latency (P8, `tests/pairing-latency.py`): a second IPC connection pings the
compositor every millisecond; worst round trip per phase, two runs each:

| Phase | This branch | main |
|---|---|---|
| idle | 15.5 / 7.5 ms | 17.5 / 8.1 ms |
| hint hold that pairs (scaled 0.84, a covered window peeks) | 10.6 / 9.0 ms | 6.9 / 12.0 ms (a long press, no pairing) |
| zone cycle (focused tap, glide to the periphery) | 15.1 / 10.1 ms | 10.4 / 10.5 ms |
| three-finger hold that pairs | 6.0 / 7.0 ms | n/a |
| Window mode entry (hints appear) | 61.2 / 64.1 ms | 63.6 / 65.9 ms |

Medians stay below 0.1 ms. Pairing adds no measurable stall. Window mode entry stalls about
60 ms on ARM test host on main as well, so it predates this branch; it is outside this change and
recorded here for P8.

**Cycled window's hint (2026-10-04, ARM test host, isolated headless sessions).** the user reported on
`2bf738e` that cycling a window by its hint left its hint where the window had been.
`tests/hint-follow-test.sh` cycles the focused window center → periphery → widget → center and an
unfocused window, with window avoidance always-on and off, at output scales 1 and 2. After each
move it checks the badge against the window's drawing through IPC, and once with no Scottland
IPC at all between the key and a screenshot, by finding the hint's letter color in the image
(the focused window is anchored, so its letter must be on its true frame). On `2bf738e` it fails
6 checks at each scale: the periphery hint stays at the old center (818,482) while the window is
drawn at 218..706, and an unfocused window's hint never reaches it within 2 s. On this branch
(the glide-end re-check above) all 14 checks pass at both scales, twice, and the hint is on the
moving window 33–64 ms after the key. The fix is the re-check when a glide ends; ship7's hint
draw-order change is not involved (the hint was in the wrong place, not the wrong order).

## Cycle rule (WK7)

An unselected window or widget first selects without moving. Already selected windows and
widgets (including Tab selections) skip that step. A widget’s next slow hint opens center.
Double-tap requests the widget step directly.

| Start zone | Repeating slow presses: other zones, then back, then the other side (repeat) |
|---|---|
| Center | periphery → widget → center → other periphery → other widget → … |
| Periphery | center → widget → periphery → other periphery → other widget → … |
| Widget | center → periphery → widget → other periphery → other widget → … |

Periphery and widget in steps 1–3 are on the start side; “other” is the opposite side. product owner decision (2026-10-07):
“after cycling through widget/periphery/center, it also cycles through the widget/periphery on the
OTHER side, when cycling using the hints.” Examples, one output, the window already selected:

- Left periphery start: center, left widget, left periphery, right periphery, right widget,
  then center again, then the left widget (not the right one: the start side stays fixed).
- Center start where WP3 chooses right: right periphery, right widget, center, left periphery,
  left widget, then right periphery again.
- Left-rail widget start: center, left periphery, left widget, right periphery, right widget,
  then center again.
- After Alt release with the window on the right periphery, the next hold starts there: center,
  right widget, right periphery, left periphery, left widget (WK3).

Edges, decided by the existing rules:

- **Placement on the other side** uses the near side’s rules for that side’s own zones: its
  remembered periphery or rail spot exactly (WP2), with that zone’s own pin (WP1/WP5) while the
  spot still reads as periphery (WP8), otherwise a fresh WP4/WP7 placement; the rail step
  widgetizes onto that side’s rail as today’s widget step does. Each visit records that side’s
  memory as today. Example: a left-periphery window remembered on the right periphery with a
  Shift pin at 60% lands on exactly that spot at 60% at step 4.
- **No room on the other side:** placement never refuses (WP2 wins even when occupied, WP4
  takes the least overlap), so the other side is always visited and never skipped (WP2:
  predictable placement, not rearrangement). Example: in the 60% case above, step 4 lands there
  even when another window now covers that spot.
- **Which side is fixed:** WP3 decides the start side of a center start once, at the loop’s
  first side step or double tap, as today. Within the loop, steps 1–3 and the double tap below
  use the start side, not WP3’s most recently visited side, which the other-side steps change.
- **Double tap (WK15)** still sends the window straight to a rail: the rail on the side the window
  is on, and the start side for a window in the center. Slow cycling resumes after that side’s
  widget step: after a start-side rail, at the step that follows it in the table; after the
  other-side rail, at step 1. A widget start sent back to its own start-side rail is the
  exception: it resumes at step 1, center, as today, not at the other periphery (core PO,
  2026-10-07). Example: a left-rail widget start goes to the center, is double-tapped back to the
  left rail, and its next slow presses go center, left periphery, left widget, right periphery;
  the same holds when the double tap comes from the left periphery.
- **Full screen:** an explicit cycle exits full screen before its first step (WK12); the
  other-side steps are ordinary steps after that.
- **Multiple outputs:** the cycle stays on the window’s output (zones belong to an output). The
  other side is that output’s opposite side, even where an output borders another one; a hint
  cycle never moves a window to another output. Example: with two screens side by side, a
  window on the left screen’s right periphery goes at step 4 to the left screen’s left periphery.
- **A window that cannot be a widget (WG1, dialogs)** skips both widget steps, the start side’s
  and the other side’s, and goes straight to the next step in the table; it never becomes a widget
  (core PO, 2026-10-07). This removes today’s press that leaves a dialog in place at its widget
  step. A dialog cannot start as a widget, so only two loops exist:

  | Dialog start | Repeating slow presses |
  |---|---|
  | Center | periphery → center → other periphery → … |
  | Periphery | center → periphery → other periphery → … |

  Example: a selected dialog on the left periphery goes center, left periphery, right periphery,
  center, and so on; no press leaves it where it was. With WP3 choosing right for a dialog in the
  center: right periphery, center, left periphery, right periphery. A double tap on a dialog still
  leaves it in place, and it leaves the cycle where it was too, so the next slow press takes the
  next step as if the repeat had not happened (WK15). Examples: a dialog in the center is selected,
  double-tapped (nothing happens), then slow-pressed: it goes to the start-side periphery. A dialog
  that started on the left periphery and went to the center, then is double-tapped: the next slow
  press returns it to the left periphery.
- Selection, the hint peek of a collapsed widget (WK34), holds (WK35, WK36, WK39), Tab (WK10),
  arrows (WK17–WK23), zone memories and placement are otherwise unchanged. No setting is added.
- Not specified: zone settings that leave a side with no periphery width. This amendment
  promises nothing there beyond what today’s placement does for steps 1–3.
## Decisions at unspecified edges

- WK13/WK31, tenets 1, 2, 3, 4 and 5 (superseded 2026-10-04 by the product owner's peek-strip decisions):
  every window peeks a strip always on and gets hint room in Window mode, best effort; the
  focused surface stays at its true position. When no room exists inside a window's zone, its
  hint still shows at the 48 px × text-scale minimum on its strip or at its center; this fallback
  may overlay another window. Recognition keeps widget circles at 48 px × text scale across client
  sizes and forms.
- WK13, decision 8 (soft relative-position preference), unspecified weight: a move away from the
  preferred direction counts double. Chosen so the preference decides between moves of similar
  size but never makes a window travel more than twice as far as it has to (P2). The preferred
  direction comes from the one window covering it most (largest overlap), comparing centers
  normalized by the two windows' sizes; identical, concentric windows have no preference.
- WK13/WK22/WK27, tenet 3: by default, exposure movement exists only to show window-mode hints.
  When the request ends, its offsets return to zero; the optional always-avoid setting keeps the
  same purely visual reservation active between requests. A move the user explicitly made remains
  committed. Esc stops a keyboard coast at its current result instead of treating an explicit move
  as a peek.
- WP4/WP5, tenets 3 and 4: a new periphery placement must read as lower priority through
  its center's zone scale. Exclude the near-center soft band when no side memory exists,
  and pin a cycle's scale target to that chosen center before the move transaction completes.
- WP4 (2026-10-04): a 5% smaller window whose center sits a few points past the center zone's
  edge still covers most of the center zone; with the user's steep curve that was 47 pt past the edge
  at 94%, read as "another spot in the center" or "unscaled". A first fix kept the whole scaled
  window clear of the center zone (about 52% for reference windows); the product owner ruled instead: as close to the
  center as possible, overlapping the center (zone and its windows) as little as possible, hanging
  a little into the zone only where that covers no center window, never half of it. How much is
  "a little" was left open; the agent chose a quarter of the window's scaled width, by tenet 4
  (concede as little scale as possible: about 62% for reference windows) against tenet 3 (the center is
  for looking: three quarters of it, and its center, stay in the periphery), comfortably short of
  the half the product owner ruled out. The quarter bounds the innermost spot; the shared placement routine then
  moves it off any window it would cover (its 1% overlap tolerance and pixel rounding may leave a
  sliver), so center windows at the edge push it outward. Where the screen can't hold that spot
  (very wide windows), it goes as far out as fits on screen (WP7): off-screen content would break
  WP7, and more overlap with the center is the smaller concession.
- WP8, tenets 2, 3 and 4: zones are what the user sees. Past the center zone's edge the scale eases
  in (the softness band), so a window dropped a few points outside still shows at 100% and the user
  put it "in the center"; recording it as a periphery spot replaced the real one and made the
  periphery step of every later cycle land at full scale. The line is the same 5% threshold WP4
  uses, so a cycle's fresh periphery spot always reads as the periphery and a drop never falls in a
  gap between the two. A Shift pin never makes a side spot the center's: the user moved it there
  and chose its scale, so it is a periphery spot with that pin, even pinned at full size (review,
  2026-10-04: treating a full-size pin as the center made the first hint press shrink the window
  in place and drop its pin and center memory). The current zone (window_zone) is unchanged for
  everything else: avoidance's center-zone bounds, the center switcher (L34), translucency and
  presenting. Whether a full-looking unpinned window just past the edge should count as a center
  window for those too is open for the user.
  Memories made before this rule (the user's live window 52 holds a right periphery spot 2 pt past the
  edge) and memories that zone settings have since moved into the center or its band are ignored
  by cycles instead of returning there: a cycle to the periphery that lands at full scale is the
  reported bug. This supersedes the earlier edge below (a remembered spot now in the center coming
  back at 100%).
- WP1/WP5 zone pins (product owner, 2026-10-04): a zone memory stores the L31 pin the window has when that
  memory is established (drop, finished keyboard or drag coast, cycle placement, the spot it is
  leaving on a cycle), or its absence, so an unpinned drop there clears that zone's pin. Edges:
  - Center: no pin is kept or restored. Tenet 4 (the center is full scale, always) and WP5's
    "center destinations are always at 100%" decide it, even though L31 lets a Shift drop leave a
    window scaled in the center for as long as it stays there. Card opens and presenting go only
    to the center, so they restore 100%.
  - Rails: no pin. Widgets are always at 100% (WG4), so a window's pin is cleared the moment it
    becomes a widget (any way: rail drop, hint cycle, double tap, keyboard push). The zone it left
    already has the pin in its memory (drag starts and cycles record it first), so every way off
    the rail starts clean: a hint cycle back to the periphery restores that zone's pin, a card
    opens at 100%, and a widget dragged off its rail follows its new zone (widget drags never pin).
  - Returns versus moves (product owner, 2026-10-04: every path by which a window leaves a periphery zone
    and returns to it restores that zone's pin). Returns put the window back on a remembered spot:
    hint presses in Window mode (WK6/WK7 slow presses, the WK15 double tap to the rail and back),
    cycles through the widget, and Esc. Esc returns the window in its original form (L27), pin
    included, and leaves the zone memory holding it; a Shift drag of an unpinned window, cancelled,
    leaves no pin. Drags and arrow pushes are moves to a new place, where L31 applies as before:
    Shift keeps the scale, otherwise the window follows the zone (tenet 3: moving it is how you
    change its priority).
  - Left and right periphery keep separate pins; a pin comes back only with its own zone's
    remembered spot and never reaches another zone. If zone settings have since put that spot
    inside the center zone (or where it shows at full scale), the spot no longer counts (WP8): the
    window is placed in the periphery afresh, with no pin.
  - Screens: the pin is the window's own scale factor, the same logical size on any screen, so it
    is applied unchanged on a screen of another size or output scale, like its normalized spot.
  - Persistence: pins travel in the desktop model's placement record (`positions[z].pin`), so a
    marked reload keeps them; closing the window forgets them with the rest of its memory. A pin
    read back (a zone pin or the current `pinned_scale`) is clamped to the scale range, 0.05 to 1;
    zero, negative or non-numeric values read as no pin.
  - Known edge: a periphery memory that zone settings have moved into the center keeps its spot
    and pin in the record until the window next establishes that zone's memory; cycles ignore it
    meanwhile (WP8).


- WK29, tenets 2 and 4: animate only the drawn position and scale, preserving the destination,
  client size and spatial memories. `cycle-spring.hpp` evaluates an underdamped unit step through
  its first peak at 180 ms, followed by a tangent-continuous cubic return to exact rest at 300 ms.
  The tail suppresses further oscillations. Position and scale use separate endpoint values;
  the screen constraint uses their combined live footprint. A 3% peak gives a small visible settle
  with only 40 ms added to the existing placement duration. A new cycle starts from the drawn
  frame; arrow/drag takeover and docking stop its transient animation through the existing glide
  cancellation path. The widget shape/fade animation is not changed.

- WK26, tenet 2 (recognition): use 15% circle overlap to visibly attach a hint without covering
  the widget's contents. Restrict the entering arc on short widgets at large text sizes to keep
  the upper count corner free. Use the theme background under an exterior circle's tint so
  recognition does not depend on the wallpaper. Tenet 4 (cheapest change): keep the existing temporary visual
  declutter, constrained vertically for widgets, without changing their geometry or memories.

- Tenet 2 (predictability): single presses act immediately; the rapid second complete hint requests
  the rail. Continue the original loop after its widget step. Prefix-free hints keep the same
  complete-label meaning at every capacity, so an `aa` prefix cannot itself trigger a shortcut.

- Tenet 4 (concede as little as possible): surface layers keep exactly their claimed chords, even
  during hints. Unclaimed navigation remains available; a claimed press before entry bypasses the hold.
- Tenet 2 (recognition): hue position follows the retained assignment slot, not the number of
  open windows. A golden-ratio sequence distributes slots over the opposite 160° arc without
  a fixed palette or recoloring existing letters. Adjacent hues jump about 61° or 99°.
  Dark colors start at HSL saturation 0.78 / lightness 0.70; light colors at 0.72 / 0.34.
  Lightness moves toward the scheme's contrasting pole until the minimum contrast reaches 3.1:1
  (rounding headroom above 3:1), checking both background and background with 5% foreground
  mixed in as a typical surface, under the 7% window and 21% badge tints. Unusual mid-tone
  backgrounds may need the opposite pole. This targets theme-following surfaces; arbitrary app
  content behind a translucent badge can differ. Missing/invalid palette values fall back to the
  compositor scheme/accent and Scottland's neutral background/foreground.
- Tenet 2 (recognition): keep assignment slots stable and reuse only closed slots. Vimarchy's
  prefix-free switch changes `a` to `aa` when capacity needs two letters; mixing `a` and `aa`
  would otherwise require a delay or extra input. Beyond two-letter capacity (676 slots), grow
  the common width again so no window loses its hint. Use the shortest common width that covers
  the currently represented slots, shrinking it when closing overflow slots leaves a smaller set.
  Width changes never reassign a window's slot.
- Tenets 2 and 3 (predictability, position means priority): if both sides have memories, the
  most recent side wins. Numerical about-equal thresholds are 1% overlap and 5% screen height.
  A new side destination keeps the nearest useful height when contention is about equal.
- Tenet 3 (position is temporary, user intent is durable): visual hint offsets return to zero
  when window mode ends. Explicit arrows, cycles and completed drags remain at the position the
  user chose; Esc stops a live keyboard coast there. Tab navigates widgets without unexpectedly
  opening them.
- Tenet 3 (position means priority): an adjoining output is an open passage where the window center meets its edge; keyboard motion transfers in layout coordinates. Widgets retain their explicit rail interaction.
- Tenet 4 (concede as little as possible): keyboard resize recovers overflow by moving the center, retaining the requested content size. This correction is scoped to keyboard resize, including late commits, and excludes mouse/touch drops.
- Tenet 4 (nothing conceded in center): a large window may exceed the center region; its center
  remains in the zone and the original content size stays intact.
- Tenet 6 (full screen focus): explicitly holding Alt is a request, so widgets may return while
  asking; notifications remain held and full screen remains in effect until the user moves/focuses.

- Tenets 2 and 3: widget arrows keep it visible in the periphery. Vertical movement coasts along
  the current rail; horizontal movement chooses the indicated rail and glides there at the same
  height. This is explicit rail placement, never a keyboard undock gesture.
- Tenet 4: resize is explicit and centered; movement never changes app size. Impossible app
  minimum/screen limits favor the app minimum, as with pointer resize.

The pure `inertia.*` owns velocity integration only. `keyboard-motion.hpp` bridges raw keys and
keyboard repeat timing into Wayfire transactions and model geometry targets. Velocities, timer
clocks and short-lived resize centering are input-controller resources; model geometry, natural
scale, rail and placement memories remain authoritative. Mode origins are cancellation snapshots,
never renderer offsets. Timers use a monotonic clock and exact constant-deceleration integration;
there is no simulation-clock IPC. A marked reload ends transient input/coasts and preserves the
committed desktop state through the existing model handover.

## Verification

WK29 coverage: `tests/cycle-overshoot-test.sh` takes a fresh `SCOTTLAND_HEADLESS_DIR` under
`build/`, starts two isolated outputs, drives real Super drags to establish memories and real
Alt/hint presses to cycle, then stops that session. Its 79 checks sample position and scale,
one target crossing, exact settlement, zero's original easing/tolerance, both horizontal edges,
top/bottom edges, maximum overshoot, minimum scale, stable output/zone/target scale and rapid
double-tap handoff to the existing widget morph. It checks widget hint restoration too.
JSON samples, original screenshots and a cropped frame strip with a target-center guide remain
beside the session directory. `tests/cycle-spring-unit.cpp` checks four amplitudes over 10,000
samples each: bounded first peak, one crossing, monotone return, exact endpoints and continuous
velocity at both joins. Compile it with `-Icore/plugin/src` into `build/`.

The branch-specific records below describe their original code, before this combined window-mode build.
They are historical evidence; the final combined matrix is recorded separately.


`tests/inertia-unit.sh` checks the independent axis math at several frame rates.
`tests/inertia-test.sh` drives actual stipc arrow presses and holds in a private headless
session with real GTK clients and widgets. It checks analytic travel, accumulation, repeats,
axis independence, rail/padding boundaries, scale samples, min/max center resize, Esc, quick
chords, KL7 claims, selected/focused targeting, live settings, fullscreen and widget form.
Screenshots and sampled states are retained beside the isolated session directory.


`tests/windowing-unit.sh` compiles the pure algorithms/controller in an isolated temporary
directory. `tests/windowing-test.sh` requires `SCOTTLAND_HEADLESS_DIR`, starts a private widget bus,
drives real stipc keyboard/pointer input, records received app keys, checks cycle and memory state,
and reloads a copied library under open windows. Artifacts (key records, screenshots, Wayfire log)
are saved beside that session directory. `tests/widgets-test.sh` supplies widget/attention/fullscreen
regression coverage and now honors the supplied directory for its display, reload library, and
artifacts too.

Integrated validation on AMD test host, 2026-10-01, code commit `756b8d7` (merges main `e76bc56`
and key-layers `9a24c92`). Main's subsequent documentation-only tip `16286df` is included
by merge `56b0cc1`; it changes no code under test.

| Suite | Result |
|---|---|
| Windowing unit | 41 passed, 0 failed |
| Windowing end-to-end | 73 passed, 0 failed |
| Key layers, including hints | 59 passed, 0 failed |
| Widgets | 146 passed, 0 failed, including 43 collapse-input/preview checks; no runner errors |
| Model seed 271828, 50 operations | 95 passed |
| Model seed 104729, 50 operations, legacy D-Bus | 100 passed |
| Focused model regressions | 7 passed, including different-scale destination-output card restore |
| Attention / launcher / widget-bus units | 5 / 17 / 16 passed |
| Config concurrency | 5 rounds passed, 20 simultaneous builds each |
| Notification focus hooks | 3 passed |

The windowing suite checks real app receipt and modifiers, all starting-zone cycles, L31 pinning
without hints (also after drop), real L20 resize, occupied memories, both sides/rails, free-side
choice, fullscreen reveal and rapid cycles, declutter/restoration, 27-window hints, and marked
reload with a live widget. It also checks normalized memory in a newer subscribed desktop snapshot,
unchanged model memories during declutter, removal on close, and external-slice filtering.
The layer suite checks claimed Alt, quick claimed chords, claims during hints, a clear while held,
and unclaimed navigation. A two-output real card drag/click reproduced the wrong-output restore
on the preceding build; the corrected build restores the destination-relative memory at 100%.

Every compositor was started after its build. Deployment used `--tests-only` in
`~/Projects/scottland-hints-merge`; `TMPDIR=~/.cache/scottland-test-tmp` and
`SCOTTLAND_HEADLESS_DIR=$XDG_RUNTIME_DIR/scottland-headless-hints-merge`, with private D-Bus and
the checkout's own helpers. Logs are in `~/.cache/scottland-hints-merge-results/final-756b8d7`. All suites exited zero,
and the isolated sessions were stopped afterward.
Headless screenshots show distinct hints tracking displaced windows and native/layer-shell surfaces.
No live session on daily Intel desktop or physical screen on AMD test host was installed into, reloaded or used.
Physical verification and rehearsal from the installed build before live reload remain the
coordinating session's rollout work.

The final matrix includes main's Super+M, transaction gravity, preview mode and settings/import
fixes. Rail placement uses pending widget size and the gravity transaction, and the collapse
raw-key tracker respects focused-surface claims and keys consumed by hints.

## Hint appearance validation (2026-10-01)

`tests/hint-style-test.sh` uses an isolated headless widget session on AMD test host, real stipc Alt
holds and Super drags, theme-following solid GTK surfaces of different sizes, a scaled side
window and a real default card. It saves light/dark screenshots and checks rendered pixel colors
for surface tint, badge fill and border, min/max/displayed sizing, complementary/adjacent hues,
contrast, live recoloring of letters/surfaces/outer halos while held, stable retained colors,
release/Esc cleanup, fullscreen and the minimum supported 5% window scale.
The unit suite checks 676 colors for each of five palettes (including a mid-tone background),
contrast through the stacked opacities, distinct hues, and different-sized badge decluttering.
The windowing suite also saves `double-hints.png` for the 27-window prefix-free labels.

Final renderer commit `2aca04c`, fixture commit `b4deede`: **641 passed, 0 failed**.
All final suite runs exited zero, including the appearance retry. The plugin binary's SHA-256
was identical across the fixture-only updates, so the full matrix exercises the renderer being
pushed. Every headless compositor started after its build.

| Suite | Result |
|---|---|
| Windowing unit (palette and mixed badge sizes included) | 59 passed |
| Appearance, real Alt + screenshot pixels | 50 passed |
| Windowing end-to-end | 73 passed |
| Key layers | 59 passed |
| Widgets (collapse/input/attention/fullscreen included) | 146 passed |
| Model seed 271828, 50 operations | 95 passed |
| Model seed 104729, 50 operations, legacy D-Bus | 100 passed |
| Focused model regressions | 7 passed |
| Attention / launcher / widget-bus units | 5 / 17 / 16 passed |
| Config concurrency | 5 rounds passed, 20 simultaneous builds each |
| Notification focus hooks | 3 passed |
| Present | 6 passed |

The appearance fixture initially raced frame attachment. Its minimum-scale case also inherited
the session's custom scale curve and kept the halo swollen under the pointer. It now waits for a
frame, clears the curve only in its private test session, moves the pointer away, waits for the
halo to rest, and records the actual frame/scale. The final 5% case shows a 72 px badge and a full
2 px rim even with a resting halo thinner than 1 px. Earlier attempts remain in the logs.

Deployment used `SCOTTLAND_DEPLOY_DIR=Projects/scottland-hint-style tests/deploy.sh HOST
--tests-only`, `TMPDIR=~/.cache/scottland-test-tmp` and
`SCOTTLAND_HEADLESS_DIR=$XDG_RUNTIME_DIR/scottland-headless-hint-style`.
Logs are on AMD test host in `~/.cache/scottland-hint-style-results/final-2aca04c`, with reviewed copies
and a final count manifest in this worktree's `build/hint-style-results/`.

Reviewed screenshots in this worktree (originals are beside the headless directory on AMD test host):

- `build/hint-style-artifacts/dark-hints.png`
- `build/hint-style-artifacts/light-hints.png`
- `build/hint-style-artifacts/light-accent-file-only-held.png`
- `build/hint-style-artifacts/fullscreen-hints.png`
- `build/hint-style-artifacts/minimum-window-scale-hints.png`
- `build/hint-style-windowing-artifacts/double-hints.png`

The light/dark shots show the min/max badges, scaled windows, surface tint, rounded rims and card
treatment. The accent-only shot shows the letter and outer halo dye changing while Alt is held;
the fullscreen and minimum-scale shots show both special border paths. The double-letter shot
checks text proportion and displacement; contrast targets theme-following surfaces, as specified
above, rather than arbitrary application colors. All isolated sessions and task tmux runners
were stopped; no Wayfire remained using this test directory. Physical verification remains
pending. No live session on daily Intel desktop or real screen on AMD test host was installed into, reloaded or used.
## Human double-tap timing regression (2026-10-04)

The user reported that hints on live build `0a1bb2e` did not double-tap to the rail.
Read-only inspection of daily Intel desktop's generated config and saved layout confirmed
`window_double_tap_delay = 300`; the last override enabled always-on window
avoidance. No test or compositor connection was made on daily Intel desktop.

The original recognizer, introduced by `8cdae8d`, compared the key-down timestamps
that completed each hint. On an unfocused window, the first hint selects under
WK6. A 120 ms key hold followed by a 250 ms gap therefore became a 370 ms repeat,
missed the interval, and took the ordinary periphery step instead of the rail
shortcut. Two-letter hints also charged the rest of the repeat's typing against
that interval: 80 ms dwell, a 150 ms gap, and 100 ms to type the remaining letter
became about 330 ms. Focused windows can mask the missed recognition because two
ordinary cycle steps also reach the rail. Instant press/release tests missed
these human-timing failures. Avoidance did not cause them.

The interval now runs from release of the first complete hint's final key to
the first physical press of the repeat. The repeat is recognized only on full
completion. Original input timestamps avoid charging compositor processing
delays. The first action remains immediate, the value/range remain unchanged,
and physical-repeat filtering and key-layer ownership retain their existing
paths. Tenet 2 chooses equal time to repeat a recognized hint regardless of its
length, rather than making users memorize a faster rhythm for longer labels.

All checks used fresh isolated AMD test host sessions started after the build, with
the checkout's shipped config, real stipc input and inspected screenshots:

| Check | Result |
|---|---|
| Exact `0a1bb2e` baseline, unfocused `a`/`aa`, both avoidance settings | Six human-gap cases fail; two faster controls pass |
| `tests/window-double-tap-test.sh`, corrected recognizer | 48 human-timing cases pass: `a`, `aa`, `sa`, focused/unfocused, avoidance on/off, 180–250 ms press intervals or 150–250 ms release gaps, 60–120 ms key dwell |
| Same test with `--guards-only` | Nine checks pass: slower cycling, held-key repeats, Tab resets, prefix-only non-action and focused-widget human repeats |
| `tests/windowing-unit.sh` | 186 passed, 0 failed, including inclusive timing boundaries, unrelated releases and timestamp wrap |
| `tests/windowing-test.sh` | 102 passed, 0 failed, including immediate first actions, cycles, slow repeats, fullscreen, memories and isolated reload |
| `tests/key-layers-test.sh` | 59 passed, 0 failed |
| `tests/widget-hints-test.sh` | 228 passed, 0 failed, including WK34 first-select peek, expiry and the repeat's center step |

The reproducer retains actual press/release times, the first selection and
geometry check, final rail state, logs and screenshots under `build/`. `--quick`
runs the eight baseline cases and intentionally fails on the old recognizer.
Physical hardware timing was not driven. Nothing was installed, neither live
desktop was reloaded, and every owned test session was stopped.

## Window mode cycles validation (2026-10-01)

Code and test commit `8cdae8d` implements WK3, WK6–WK9 and WK15–WK16 above. The setting is
`scottland/window_double_tap_delay` (300 ms default). Cycle order has a standalone pure function;
the controller receives monotonic input press/release timestamps, so timing boundaries are deterministic in units.

| Suite on AMD test host | Result |
|---|---|
| `tests/windowing-unit.sh` | 57 passed, 0 failed |
| `tests/windowing-test.sh` | 84 passed, 0 failed |
| `tests/widgets-test.sh` | 146 passed, 0 failed; no runner errors |

Real stipc input covers each starting zone’s full loop, repeated periphery loops, selected and
unselected windows, switching hints, double-taps from both ordinary zones and from a widget,
a widget no-op preserving its view identity and memories, repeat suppression, slower presses,
live interval changes, and complete two-letter hints. Existing fullscreen exit/queued actions,
reload, normalized memories, contention and WP7 padding checks also pass. Headless hints were
captured and visually inspected. Physical-screen verification remains pending.

Deployment used `SCOTTLAND_DEPLOY_DIR=Projects/scottland-cycles tests/deploy.sh test-host --tests-only`,
`TMPDIR=$HOME/.cache/scottland-test-tmp`, and
`SCOTTLAND_HEADLESS_DIR=$XDG_RUNTIME_DIR/scottland-headless-cycles`, with private D-Bus and the
checkout’s own helpers. Source hashes matched this commit. Each compositor started after the
build; only isolated test sessions were used. Logs are retained in
`~/.cache/scottland-cycles-results/` on AMD test host. Neither daily Intel desktop’s live session nor AMD test host’s
physical screen was touched. All isolated sessions were stopped after testing.

## Inertia validation (2026-10-01)

Final code: `bd4ca0f` (with `ec0a1e9` integration and `a61ba7c` independent math).
All 16 suites below exited zero on AMD test host: **717 checks passed, zero failed**.
Config concurrency counts five rounds, each containing 20 simultaneous config builds.

| Suite | Passed |
|---|---:|
| `tests/inertia-unit.sh` | 28 |
| `tests/inertia-test.sh` (real stipc input) | 43 |
| `tests/windowing-unit.sh` | 41 |
| `tests/windowing-test.sh` | 74 |
| `tests/key-layers-test.sh` | 59 |
| `tests/widgets-test.sh` | 146 |
| Retired widget-morph suite (historical) | 76 |
| `tests/state-model-test.sh 271828 50` | 95 |
| `tests/state-model-test.sh 104729 50`, legacy D-Bus | 100 |
| `tests/state-regressions-test.sh` | 7 |
| `tests/upgrade-test.sh` (archived legacy main `ea1d0f4`) | 2 |
| Attention / launcher / widget-bus units | 5 / 17 / 16 |
| `tests/build-config-test.sh` | 5 rounds |
| `tests/omarchy-focus-test.sh` | 3 |

The 43 motion checks cover a default impulse's analytic travel (within native pixel rounding),
accumulation with repeated physical presses and timed held-key repeats, diagonal axes, stops at
padding and rails, absence of bounce/widgetization, and live center-based scale samples. Resize
checks cover all four directions, late client commits, strict screen-minus-padding caps, app
minimum sizes and settled odd sizes. Esc checks include movement, resize, fullscreen, widget
rail changes, hint-opened widgets, and resize followed by a dock cycle and widget movement.
Quick Alt+arrow and exact KL7 movement/resize claims reach the app; selected and current-focus
targets, live settings and Ctrl's widget no-op are independently checked.

The maximum client size cap rounds down before requests: rounding up could exceed padding by a
pixel and shift the next resize's anchor through odd-size rounding. Commit and tick centering
both use L20's pixel rounding, with the anchor retained until 300 ms after the latest client
geometry commit. Cancellation's settling resource leaves the existing glide/scale renderer intact.

Deployment used `SCOTTLAND_DEPLOY_DIR=Projects/scottland-inertia tests/deploy.sh HOST
--tests-only`, with `TMPDIR=$HOME/.cache/scottland-test-tmp` and
`SCOTTLAND_HEADLESS_DIR=$XDG_RUNTIME_DIR/scottland-headless-inertia`. Every ordinary test
compositor started after the final build, using checkout-local helpers and private D-Bus.
The legacy upgrade used a `git archive` snapshot under this checkout's `build/legacy-upgrade`,
with current XML metadata registering the new options and the original legacy plugin/helpers;
no other checkout was modified. The older compositor was deliberately replaced by this build
under open windows, and its surviving launch identity and subsequent badge routing passed.

Final logs and exit/pass counts are in
`~/.cache/scottland-inertia-results/final-bd4ca0f/` on AMD test host. Inertia screenshots and scale
samples are in `$XDG_RUNTIME_DIR/scottland-headless-inertia.inertia-artifacts/`; rail-boundary,
maximum-resize and restored-widget screenshots were inspected. All isolated sessions were
stopped. No live session on daily Intel desktop or physical screen on AMD test host was used or reloaded.
Statuses remain **implemented (headless)**; physical verification is intentionally not claimed.

## Combined window mode validation (2026-10-01)

At this validation `window-mode` combined integrate's goo (then off by default; on by default since 2026-10-01), hint styling and O5 shortcut rule
with `hint-cycles` and `inertial-keys`. Code under test: `f9568ec`; the subsequent validation
commit changes documentation only. Integrate's WK1–WK14 keep their IDs: WK6–WK9 now express
the start-relative loops and skipped redundant select. WK15–WK16 cover double-tap recognition;
the inertia branch's eight rules are WK17–WK24, in their original order: impulses, targeting,
live scale, keyboard boundaries, resize, commit/cancel, widgets, settings/input routing.

WK20 now stops vertical window motion with 100 logical pt visible and morphs outward-moving
windows into rail widgets at side contact. Tenets 2 (recognition) and 3 (position means priority)
decide contact: the live scaled footprint reaches the inner rail boundary, not the center or an
invisible pointer. Tenet 2 also keeps a footprint shorter than 100 pt wholly visible. WG1's dialog
exclusion remains: an ineligible window stops on contact. Existing widgets stop at WK23's rail limits. Touching output edges permit passage, preserving global center,
velocity and existing focus. Esc restores the starting output too. Keyboard resize (WK21)
retains its center until the scaled footprint overflows, then pushes it inside, including late
client commits. Mouse/touch drops and exact remembered cycle destinations keep their own rules.

All 17 suites have successful runs on AMD test host: **893 checks**, counting five config-concurrency
rounds and the goo-model aggregate as one check. The duplicate model confirmation is not added
to that total. Each suite below exited zero in its successful run.

| Suite | Passed |
|---|---:|
| Windowing unit (palette, mixed badges, start-relative loops and double-taps) | 75 |
| Inertia unit (including boundary stops and axis isolation) | 39 |
| Inertia real input, one output | 61 |
| Inertia real input, two-output crossing, return and Esc | 8 |
| Windowing end-to-end | 84 |
| Hint appearance | 50 |
| Key layers | 59 |
| Widgets, goo off | 146 |
| Widgets, goo on | 146 |
| Retired widget-morph suite (historical) | 76 |
| Model seed 271828, 50 operations | 95 (two successful runs) |
| Focused model regressions | 7 |
| Attention / launcher / widget-bus units | 5 / 17 / 16 |
| Config concurrency | 5 rounds, 20 simultaneous builds each |
| Notification focus hooks | 3 |
| Goo-model unit | 1 aggregate (falloff, bridging, volume, clipping, finite input, curves, swell, fullscreen) |

The first bounce build's two-output return/cancel checks exposed lost keyboard focus on transfer;
`f9568ec` fixes that and explicitly selects the arrow target when a hint skips its select step.
The final matrix's first model attempt stopped at the initial docking audit: the card's diagnostic
render report was revision 7/version 35 while the service was revision 8/version 37. All compared
visible card fields matched. Two unchanged-code reruns passed all 95 checks each; no assertion,
timeout or production code was changed to obtain these passes. The transient diagnostic mismatch's
cause is unconfirmed, and the original failure observations/log are retained alongside the reruns.

Deployment used `SCOTTLAND_DEPLOY_DIR=Projects/scottland-wm tests/deploy.sh test-host --tests-only`,
`TMPDIR=$HOME/.cache/scottland-test-tmp` and
`SCOTTLAND_HEADLESS_DIR=$XDG_RUNTIME_DIR/scottland-headless-wm`. Plugin and test source hashes
matched the worktree. Every compositor started after the build, with checkout-local helpers and
private widget D-Bus. Marked reloads were exercised only within the isolated test sessions.
All isolated runtimes were stopped. No other checkout or live desktop was modified, and AMD test host's
physical screen was not used. Status remains **implemented (headless)**; physical verification
is not claimed.

Logs, original exit records and a successful-run manifest are on AMD test host in
`~/.cache/scottland-window-mode-results/final-f9568ec/`, with a local copy under
`build/window-mode-results/final-f9568ec/`. Reviewed screenshots are under
`build/window-mode-artifacts/`: `inertia/rail-boundary.png`,
`two-output/two-output-crossing-restored.png`, `windowing/double-hints.png`,
`appearance/dark-hints.png` and `appearance/minimum-window-scale-hints.png`.


Goo-default follow-up (2026-10-01): WK14 uses the shared goo source dye with immediate palette
replacement; the 2 px goo rim built then was removed (the user: window mode just tints the goo; goo.md).
Hint styling passed 51 checks with the default goo, 51 with the fallback halo, and 51 with
GLES 2/packed goo. Windowing passed 84 per mode; inertia passed 61 single-output plus
8 two-output checks per mode. See [goo-default validation](goo.md#goo-default-validation-2026-10-01).

## WK26 validation (2026-10-02, daily Intel desktop headless)

Based on `e63ad97`, using only this checkout's plugin and helpers. Every run had its own
`SCOTTLAND_HEADLESS_DIR` under `build/wk26/`; screenshots, sampled geometry and logs remain
there. Sessions were stopped and their directories removed. Neither the main checkout nor
`wayland-1` was modified; this is headless validation, not physical-display verification.

| Suite | Result |
|---|---|
| Windowing unit suite | **83 passed**; includes stacked mixed-size rail hints at both screen ends, free-window collisions and a window pinned to a screen boundary |
| `tests/widget-hints-test.sh`, goo on/off | **167 passed each**; real Alt holds, Super+M and pointer drags; cards and a third-party widget; both rails, expanded/collapsed, stacked hints, release/Esc, unchanged placement, live 1.5×/3× text sizes and screen ends |
| `tests/hint-style-test.sh`, goo on/off | **53 passed each**; existing palette, tint, goo/rim, fullscreen and size checks, plus exterior-circle fill pixels and letter contrast in both themes |
| `tests/windowing-test.sh` | **84 passed**, including cycles, input ownership, fullscreen, geometry/memories, reload and prefix-free hints |
| `tests/widgets-test.sh` | **146 passed**, including **43 input regressions** |
| Shortcut fixture using `TMPDIR` under `build/` | **14 passed**; fixture storage now honors the caller's temporary directory |

The final solver resolves residual rail/window collisions vertically, including when a window
has already reached the screen's horizontal clamp. Window-only declutter remains unchanged.
Screenshots were inspected for attachment, readable backgrounds and stacked/edge placement.

A further **167-check** run staged only the card QML from `badges-fixedsize` at `c3e928f`
in `build/wk26/count-corner-fixture/`, without merging or modifying that branch. Its relocated
22-pixel-high rounded count badge stays clear of the exterior hint at all tested text sizes;
the nearest rounded end is 11 pixels inward/down from the frame's upper inward corner.
The compatibility screenshots are in `build/wk26/count-corner-integration.widget-hints-artifacts/`.
The new suite accepts `SCOTTLAND_WIDGET_PATH` for this isolated fixture override.

## WK29 validation (2026-10-02, daily Intel desktop headless)

Only `scottland-overshoot` and its fresh headless sessions were used. All session directories,
screenshots, frame strips, sampled JSON, build logs and source/library hashes are under
`build/wk29/`. Each session started after its tested build. No private `XDG_RUNTIME_DIR`, personal
config, dev install, physical display, live widget service or live checkout was used.

The final spring suite (`spring-verified`) passed **79 checks**. Both free-space directions pass
their target once, with measured peaks about 2.9–3.0% (the configured peak is 3%), then reach exact
position and target scale by the post-340 ms samples. Screen constraints reduce the excursion at
the edges, including the seam to the second output. Zero retains the old easing and its existing
0.0005 scale tolerance. The maximum 10% setting stays bounded at the minimum 5% scale. The rapid
double-tap check caught and now guards the ordering of docking's snapshot and spring cancellation:
the existing widget transition captures the drawn frame before stopping its glide. All four pure
spring amplitude cases passed, as did XML/Python/shell syntax checks and `git diff --check`.

The requested broad suites were run. The final-source serial matrix is **not clean**:

| Suite | Result |
|---|---|
| Windowing | 83 passed, 1 failed: the app was not yet hidden at the slow-cycle widget-arrival check; subsequent cycles and memories passed |
| Hint appearance | 53 passed, 0 failed |
| Inertia | 61 passed on one output; 7 passed, 1 failed on two outputs (sampled monotonicity at the seam; travel, transfer, return and Esc passed) |
| Retired widget-morph suite (historical) | 182 passed, 4 failed: Esc-return intermediate-frame/field sampling and goo collapse/reversal field sampling; cycle and double-tap paths passed |

Earlier runs include 84/84 windowing and 61+8 inertia passes, but also an IPC resource exception,
an Esc-resize failure and varying morph sampling failures. Their logs are retained, not replaced
by the successful runs. A separate control using this same build with `cycle_overshoot=0` also
reproduced missing intermediate goo/crossfade samples; the new spring is not required for those
failures. That does not establish the cause of every failure or prove the complete matrix green.
No broad-suite assertions or timing tolerances were changed. Physical verification and S14's
Window mode tab remain pending. Inspect `spring-verified.cycle-artifacts/frame-strip.png` (cyan
line = target center) and the original full-output captures beside it.

## WK28: pop and circle liquid (2026-10-02)

Tenet 2 (recognition, not recall) guides the motion: preserve the assignment and its
attachment while it becomes visible. A circle grows for 200 ms with one approximately
5% overshoot and no oscillation; its texture, including the letter, fades in with the
scale. Release/Esc shrinks it over 100 ms. Switching between a window and its widget
retains the hint node and eases its anchor and diameter over 160 ms. Existing declutter
transforms remain the position authority (WK27's historical inertia pause was
superseded by live avoidance in the 2026-10-02 follow-up). The desktop's
`org.gnome.desktop.interface enable-animations=false` is carried as `reduced_motion`
in the session palette and removes the pop, relocation and declutter easing. The
palette watcher follows changes live; absent that preference, animation is enabled.

Each visible circle contributes its animated center, radius, thickness and hint dye
as a foreground round source to the existing screen liquid. Its film over app content
uses its own thickness, even with window overlap film disabled. Exterior circles join
the widget's source naturally. They are visual-only sources: input excludes them so
letters, circle interiors and their liquid never acquire grab or resize ownership.
Goo disabled or unavailable uses a soft dyed halo with a 2 px outside edge. The badge's
settled fill, type size, palette contrast and logical sizing stay the same.

Textures are cached at their target raster size and scaled during motion. Settled
hint and displacement nodes no longer cause unconditional damage every hint tick.
Small closed circle bands use the packed path’s existing displacement damping on
both GPU paths while circles are present, so a constant-height wave cannot keep a
ring awake forever. The simulation still waits for visible wave energy to settle. When every emitting
source is hinted, the draw uses WK14's immediate contribution-weighted hint dye;
convergence of the hidden simulation dye does not keep the output awake. Leaving
hints changes the sources and wakes ordinary dye simulation again.

`tests/hint-pop-test.sh` uses real Alt holds and retains entry/exit frame strips,
settled goo/fallback screenshots, JSON geometry/scale samples, zero-window-film and
reduced-motion evidence. `tests/goo-bench.sh REPO STATE_DIR 10 --hints` keeps all four
original GO10 cases and adds held-hint attention and settled cases using the same
six-window/two-widget fixture. All state directories, temporary files and artifacts
for this change are under `build/wk28-results/`; no live session or installed build
is changed. This is headless verification, not physical-display verification.

Validation uses fresh isolated compositors on daily Intel desktop (Xe) and AMD test host (RX 580),
started after the tested build; all owned sessions are stopped and their state
directories removed. No physical display, live widget service or live checkout is
used. The AMD test host test-only checkout is `Projects/scottland-wk28-hintgoo-tests`.

| Check | Result |
|---|---|
| Pop, one overshoot, exit shrink, circle dye, widget connection, zero window film, reduced motion; Xe normal / packed GLES 2 | 19 / 19 passed |
| Unsupported GPU: animated fallback circles | 16 passed |
| Same pop/liquid checks on RX 580 | 19 passed |
| Hint style, dark/light contrast, live palette, fullscreen, 5% window scale; goo on / off | 53 / 53 passed on both GPUs |
| Widget hints: both rails, expanded/collapsed, custom widgets, text scaling and declutter | 167 passed on both GPUs |
| Windowing input, cycles, stable assignments, fullscreen, reload and overflow labels | 84 passed on both GPUs |
| Goo input, settings, palette, fallback and sleep on final Xe build | 46 passed |
| CPU goo model, including round islands, zero window film and pop thickness | all assertions passed |

The tiny-window style probe now samples outside the combined circle/window
silhouette: a 72 px circle can enclose a 5%-scale window and obscure the former
probe at its top edge. Its color threshold is unchanged. Initial failures and
iterations are retained: one join probe crossed the antialiased inner edge; slow
PNG capture missed short animation intervals, so motion is sampled independently
of screenshot readback; an initial compositor startup outran first-use shader
compilation; and the first held-hint benchmark exposed the closed-ring sleep issue.

Evidence is in `build/wk28-results/`. `pop-delivery.hint-pop-artifacts/` contains
inspected `goo-enter-strip.png`, `goo-exit-strip.png`, `goo-settled.png`,
`fallback-enter-strip.png`, `fallback-exit-strip.png`, `fallback-settled.png`,
`goo-zero-window-film.png` and `reduced-motion.png`, plus unscaled individual
frames and independently sampled motion. `pop-wave-packed.hint-pop-artifacts/`
holds the packed-path checks. The initial and final benchmark logs are retained;
GO10's cost and the additional held-hint workload are recorded in [goo.md](goo.md#wk28-hint-circle-cost-2026-10-02).

## WK20 no-bounce edges (2026-10-02, isolated headless)

Keyboard pushes and L32 drag coasts share the movement-boundary handler and a constant-deceleration
integrator with no restitution. Resize containment remains in its own WK21 handler. Side contact ends the app's
motion and invokes WG22 once, retaining the app image through widget startup. Esc restores the
Alt-down window even during that startup/morph. Existing widgets also stop at WK23 rail limits.

Validation and retained artifact paths: [drag-coast.md](drag-coast.md#wk20-edge-replacement-2026-10-02).
Only isolated headless sessions were used, with shipped config and the normal runtime directory;
no live session or live widget service was touched. WK20 remains **implemented (headless)**,
not physical-screen verified.

## WG23 / WK30 validation (2026-10-02, isolated headless)

`tests/hint-style-test.sh` passed **53 checks** with the exterior widget badge at 2/3 of window badge size, preserving the same minimum, maximum and 1.5× text scaling ratio. `tests/widget-hints-test.sh` passed **170 checks**, including real Alt input: a widget’s first hint selects in place, its next slow hint opens center, and Tab selection makes the next hint open immediately. `tests/windowing-test.sh` passed **84 checks**, including the widget-start loop, double-tap behavior and cycle state. `tests/windowing-unit.sh` passed **95 checks**. Screenshots and logs are under `build/elastic-final/`; only isolated headless sessions were used.

## WK31 algorithm research (2026-10-02)

Considered [Mapbox polylabel](https://github.com/mapbox/polylabel), a priority-queue
branch-and-bound search for a polygon's largest inscribed circle; a
[largest empty rectangle](https://drops.dagstuhl.de/storage/00lipics/lipics-vol189-socg2021/LIPIcs.SoCG.2021.24/LIPIcs.SoCG.2021.24.pdf),
which optimizes rectangular area rather than this circular badge; and a raster distance
transform, which would allocate resolution-dependent masks and approximate small slivers.
Chosen: polylabel's 1-Lipschitz clearance bound, evaluated analytically against an output-clipped
rectangle and foreground rectangle union. Positive clearance is exactly the available circle
radius; this avoids polygon ring construction and handles disconnected pieces and unions. A
visible-label search samples opposite coarse regions first, then refines only while the requested
badge still needs more clearance, to 0.5 logical px when its 250 μs sub-deadline permits. No
third-party implementation is copied. Equal probes have a stable order, with center proximity
breaking exact clearance ties.

For window movement, considered [PRISM (Gansner and Hu)](https://www.graphviz.org/documentation/GH10.pdf)
and its [Graphviz integration](https://graphviz.org/docs/attrs/overlap/): they minimize node
overlap, but overlap itself is not WK31's goal. The first implementation minimized whole-window
intersection; the product owner's live review corrected the objective. The exposure solver instead searches
circle centers outside foreground rectangles and chooses the least window movement that
contains a proportional badge there. The far-apart-first samples of opposite screen and
occluder-edge placements apply only inside `visible_label`, where the hint circle is placed.
Window-move candidates are a separate nearest-travel search, as specified by P1/P2/P11. A moved
window retains its beneficiary, axis and direction. Contact candidates on that one-dimensional ray
are ranked by offset from true geometry, so the window returns along the same way when the
obstruction recedes; a different way is considered only when the retained one has no valid placement.
A wanted-size circle is a satisficing target; one layout refresh has a shared 2 ms deadline. If a
solve is truncated, it holds the last checked targets for that frame and retries the unchanged layout
after the next 16 ms tick, under the same deadline. Animation-only frames never start a solve. Only
if the wanted diameter cannot fit within the output does it search smaller sizes down to the readable
floor. An unfocused foreground window can move to expose a fully covered rear
one; the focused surface is fixed (WK13). Movement is bounded so a badge-sized portion remains on
screen; a whole large window need not fit. Fixed widgets retain vertical-only motion and their
exterior circles.
Widgets retain the existing vertical badge solver; their displaced frames and exterior circles
are fixed obstacles for windows. Actual scene order determines foreground occlusion after the
solve. The bridge caches local hint anchors and clearance-limited diameters across completed solves;
pending work retries against the same true frames until inputs change. Pure placement and declutter
remain independent of Wayfire.

## WK13 / WK31 exposure validation (2026-10-02, isolated headless)

The initial whole-window overlap solver was superseded after the user clarified that
window movement serves only to reveal an interior hint circle. The final build
uses the exposure solver above. In the user's left-strip layout, the rear window
moves roughly 62 logical px to fit its 132 px circle in the exposed strip;
the front window stays put and its hint remains inside it. A completely covered
three-window stack reveals all three proportional, interior circles by moving
foreground surfaces temporarily. Every visible badge's circle pixels were
checked against its own drawn rectangle and all rectangles above it; the
real Alt hold and raise use Wayfire stipc input. A focus raise conceals
potentially covered badges immediately, before the next placement tick.

Only this checkout's build and isolated headless sessions were used. Test
sessions used shipped config and the normal runtime directory; screenshots
and logs are under `build/wk31-followup/`. The session directories were
stopped and removed by the test harness. The live checkout, `wayland-1`,
services and personal config were not changed. Physical-display verification
remains outstanding under D2.

| Suite | Final result |
|---|---|
| `tests/hint-visible-test.sh` | **57 passed** (twice after the focus-transition fix): circle pixel masks, the user's left strip, fully covered windows, proportional sizes, transient raise, stability, geometry/memory preservation, release/Esc |
| `tests/hint-style-test.sh` | **53 passed**: surface tint, shifted fullscreen rim, 5% displayed scale and WK28 goo/pop |
| `tests/widget-hints-test.sh` | **170 passed**: exterior attachment, consistent WK30 size, widget interactions and text scaling |
| `tests/windowing-test.sh` | **84 passed**: real input, fullscreen, cycles, geometry/memories and overflow hints |
| `tests/windowing-unit.sh` | **108 passed**: least exposure movement, visible clearance, full coverage and bounded placement |

Final screenshots: `build/wk31-followup/visible-fixed.hint-visible-artifacts/reference-left-strip.png`
with its JSON, `fully-hidden.png`, and `stack-held.png`. The corresponding
logs are `visible-fixed.log`, `visible-postfocus-confirm.log`,
`style-postfocus.log`, `widgets-postfocus.log`, `windowing-postfocus.log`,
and `unit-final.log`. No live session was reloaded.

## Historical WK13 / WK27 / WK31 / WP4–WP5 validation (always-on avoidance)

This run predates the temporary-avoidance correction below. It records the previous always-on
behavior and its test results; the current behavior and current test evidence follow it.

The user's new rule makes keyboard focus the layout anchor. In a three-window stack,
real Alt input shows the focused front at exactly its true geometry while the two
fully covered windows expose interior circles. Selecting a shifted rear window
with its hint raises it and eases its temporary offset to zero; the others
move around it. During a real held Right arrow, the focused window's avoidance
offset stays zero and the other offsets change while its geometry moves. Circle
pixels and letter dye are checked against the current foreground rectangles
before, after, and during the handoff. The first front window's 132 px circle
fits; the packed side strips cap the other two near 129–130 px. A focused
output-sized surface is a geometric exception: it cannot move (WK13), and a
wholly covered rear hint waits for a visible region (WK31).

An unremembered real hint cycle now lands in the periphery at a scale no greater
than 0.95, and its applied scale matches the center's zone scale after the
cycle. A real outward arrow push preserves that agreement. The avoidance
check also uses a real pointer drag outside Alt: the focused window follows its
true drop path while the others reflow. Screenshots and logs are under
`build/wk31-round2/test-host-final/`, including `visible/fully-hidden.png`,
`visible/fully-hidden-selected.png`, `visible/fully-hidden-pushed.png`,
`visible/always-on-after-drag.png`, and `windowing/new-periphery.png` and
`windowing/periphery-arrow.png`. Tests ran only in isolated headless sessions
on AMD test host with checkout-local hooks and real stipc input. The shared dev
install, live session and services were untouched. Physical-display
verification remains outstanding under D2.

| Suite | Result |
|---|---|
| `tests/hint-visible-test.sh` | **83 passed**: interior pixel masks, focus anchoring, selection return, live arrow reflow and pointer drag outside Alt |
| `tests/windowing-test.sh` | **86 passed**: real periphery cycle and arrow scale agreement, plus existing windowing cases |
| `tests/windowing-unit.sh` | **111 passed**: anchored exposure and fixed widget constraints, plus placement cases |
| `tests/hint-style-test.sh` | **53 passed** |
| `tests/widget-hints-test.sh` | **170 passed** |
| `tests/inertia-test.sh` | **65 single-output and 8 two-output passed** |

## Temporary window avoidance and explicit moves (2026-10-02, AMD test host headless)

Tenet 3 guides the lifetime: moving a window visually just to expose a hint ends with the hint
request. Real Alt and Esc input through stipc returns every hint offset to zero; checks compare
drawn bounds with true frame geometry after easing. Geometry and placement memories are unchanged
when avoidance alone moves a window. Explicit arrow moves, widget rail moves, resize and completed
drag drops stay committed after Alt release or Esc. Esc ends an arrow coast at its current result,
and late client resize commits keep their center anchored while settling. Pointer drags outside
window mode create no hint offsets.

The final serial AMD test host run used only isolated headless sessions and checkout-local hooks. It
stopped every session, removed its runtime directories and retained the logs/screens under the
daily Intel desktop checkout's `build/part1-test-host/final/`. No dev-install, reload or live session was touched.
Physical-display verification remains outstanding under D2.

| Suite | Result |
|---|---|
| `tests/hint-visible-test.sh` | **85 passed**: exact true geometry after Alt/Esc, no offsets outside mode, live exposure, arrow moves and a drag from a shifted hint |
| `tests/windowing-test.sh` | **102 passed**: hints, input ownership, cycles, geometry/memories, fullscreen, rails and overflow labels |
| `tests/inertia-test.sh` | **73 passed** on one output; **8 passed** on two outputs, including retained moves and resize results after Esc |

Screenshots include `hint-visible/stack-held.png`, `fully-hidden-pushed.png`,
`hint-drag-before.png`, `hint-drag-after.png`, `no-avoidance-after-drag.png`,
`inertia/two-output-crossing-kept.png`, `inertia/widget-move-kept.png`, and
`windowing/periphery-arrow.png`.

## Optional always-on window avoidance (2026-10-03, AMD test host headless)

`scottland/window_avoidance_always` defaults on and is available in the Window mode Settings tab,
plugin metadata and `scottland-ctl`. The old `scottland/hint_avoidance_always` key remains honored
as a compatibility alias. With the setting on, window avoidance reserves hint-circle space outside
Window mode using scene offsets only; it does not alter true geometry or widget state. Disabling it
eases every offset back to its true position. The settings checks cover default, live on/off changes,
Save/reopen, Defaults and Cancel. The stress fixture overlaps six large windows, checks outward
shifts toward the rails with attention breathing, and uses real input for ten widgetize/restore
cycles of the same window.

AMD test host headless results: `tests/settings-help-test.sh` **177 passed**;
`tests/hint-avoidance-always-test.sh` **40 passed**, including geometry/widget invariance and all
ten widget cycles. Settled Wayfire CPU was **8.7% of one core** during the three-second sample.
Artifacts are in `build/part5-test-host/settings-help/` and
`build/part5-test-host/avoidance-always/`, including the overlap, attention and widget-cycle
screenshots plus `stress-metrics.json`. Sessions and their private state directories were stopped
and removed. The always-on preference has not been applied to the user's live session because it is
read-only under the host rule. To enable it in a personal installation, add this to
`~/.config/scottland/overrides.ini`:

```ini
[scottland]
window_avoidance_always = true
```

## Bounded window avoidance and easing regression (2026-10-03, AMD test host)

The captured 9:48:26 AM PT hang core's Wayfire main thread was in
`step_hints -> expose_window_hints -> least_exposure_move -> visible_label`; the
label search had accumulated 894 tied plateau cells. The pre-fix real-input drag
fixture reproduced a 393.05 ms peak Wayfire IPC request (over its 250 ms
responsiveness limit). That earlier solver consumed true frame geometry, ran
only on layout changes (at most every 16 ms during sustained changes), and
observed a shared 2 ms search deadline with at most 250 μs per label. Its move
search also used opposite-first ordering, although the user's guidance was only for
`visible_label`; that order violated the intended nearest-move search. The
independent simulation below showed that stateless cost ties also flip even
without a deadline, so correcting probe order alone was not sufficient. The
requested badge diameter is a satisficing target: refinement ends once the
least-travel fit is confirmed. This earlier revision accepted a checked
best-so-far answer at deadline and restarted from the previous target. The
temporal-coherence review below replaces that behavior with a one-frame hold
when movement search is truncated. Animation frames only ease toward the last
target.

On the final build, the real pointer-drag fixture with six large overlapping
windows, always-on avoidance and breathing attention completed 38 solves; the
largest measured full solve was **2.533 ms** for the 2 ms search budget (the
fixture asserts under 4 ms), and the slowest Wayfire IPC request was **0.951
ms**. Across seven samples after the pointer stopped, solve counts remained
`[37, 37, 37, 37, 37, 37, 37]`, showing that the drawn offset did not trigger
another solve. The selected window's real frame moved from `(179, 86)` to
`(335, -25)` while remaining a window; another window took the avoidance offset.
Before-fix and after-drag screenshots and machine-readable samples are retained
under `build/avoidance-animation-test-host/test-host-output-final/avoidance-animation-test-host/`.
The pre-fix 393.05 ms measurement is under
`build/avoidance-animation-test-host/baseline/`.

| AMD test host check | Result |
|---|---|
| `tests/windowing-unit.sh` | **113 passed**; forced 1 ns deadline returns the same finite, valid badge placement on repeated solves |
| `tests/hint-visible-test.sh` | **85 passed**; fully covered stacks, true geometry, release/Esc and explicit moves |
| `tests/hint-avoidance-animation-test.sh` | **15 passed**; eased entry/exit, always-on reflow, setting-off return, and reduced-motion snap |
| `tests/hint-avoidance-hang-test.sh` | **10 passed**; live drag, breathing attention, stable stationary count, timing and IPC responsiveness |
| `tests/windowing-test.sh` | **102 passed** |

The test host load average just before the final drag run was 0.40/0.29/0.38;
no other Wayfire process was running. Each fixture used this checkout's
`SCOTTLAND_HEADLESS_DIR`; all its compositors and exact runtime directories were
stopped and removed. Screenshots include `window-mode-avoiding.png`,
`always-on-new-large-window.png`, `before-live-drag.png` and `after-live-drag.png`.
This is AMD test host headless verification with stipc input, not physical-display
verification.

## WK13 / WK31 optimized merged-build recheck (2026-10-03, AMD test host)

The `ship-merged5` build includes the optimized GO19 Makefile configuration.
This recheck predates the temporal-coherence correction below. The label and
placement searches shared 250 μs / 2 ms deadlines; window moves were still
checked opposite-edge-first, before the subsequent correction restricted that
order to `visible_label`. A layout with no positive-clearance point centers its hint on the window; otherwise the best checked point is used.
In all cases, including a forced 1 ns budget, the ordinary hint stays visible
at or above 48 × text scale even if it overlaps foreground content. Widget and
window hints share that readable floor, replacing the previous 32 × text scale
window floor.

| Merged-build AMD test host check | Result |
|---|---|
| `tests/windowing-unit.sh` | **114 passed**; forced 1 ns deadline returns a finite, centered minimum hint consistently |
| `tests/hint-style-test.sh` | **53 passed**; 5% window scale retains the 48 px × text-scale floor |
| `tests/hint-visible-test.sh` | **85 passed**; Alt/Esc return, no-room visibility and explicit moves |
| `tests/hint-avoidance-animation-test.sh` | **15 passed**; easing in/out, always-on reflow and reduced-motion snap |
| `tests/hint-avoidance-hang-test.sh` | **10 passed**; real drag with attention, bounded solve, IPC and stationary stability |
| `tests/windowing-test.sh` | **102 passed** |

The optimized-build drag run completed 38 solves under a 2 ms search budget;
the latest largest measured solve was **2.030 ms** and the slowest IPC request
was **1.105 ms**. The fixture allows up to 4 ms for total solve overhead. Repeated
stationary samples kept the solve count fixed at 37 after the final pointer
position. A 1 ns-budget unit case confirms the fallback remains finite and
stable. Logs and screenshots are under
`build/ship-merged5-evidence/avoidance-{animation,hang,visible}/`.

### ship-merged6 recheck (optimized AMD test host build)

The hang-stress rerun completed **10/10** checks with the 2 ms search budget,
38 drag solves, a largest solve of **2.041 ms**, and a slowest IPC request of
**2.400 ms**; the fixture's total-solve ceiling is 4 ms. Stationary samples kept
the solve count stable after the last pointer position. An earlier run failed only
the timing assertion at 5.808 ms while another headless compositor and a widget
process were consuming CPU; neither process was stopped. After that activity ended,
the rerun passed. Logs and timing samples are under
`build/ship-merged6-evidence/avoidance-hang/`.

## P11 temporal coherence review and regression (2026-10-04, AMD test host)

The earlier recon used five large overlapping windows, always-on window
avoidance, a real stipc Super+drag with one-pixel pointer steps through a
cluster, a reversal, and a stationary hold while attention breathed. Across
**820 input/frame samples** it recorded **782 solves; all 782 reached the 2 ms
deadline**. The old targets flipped 58, 8, 6 and 74 times for the four displaced
windows, with jumps up to 423.95 px. The captured trace showed opposite-edge
window-move probes on deadline. That probe order was a bug; the user clarified that
far-apart-first applies only inside `visible_label`, never to choosing a window
move.

The independent unbounded simulation found the original discontinuity: a
stateless least-travel-from-rest solve flips between equal left/right minima as
the dragged window crosses a midpoint, even with no deadline. The review also
identified a P3/P2 defect in the in-progress branch: a displaced target could
remain after its obstruction had moved away. Its replay omitted
`branch_owner`, `branch_axis` and `branch_sign`, so it did not model the bridge's
retained-way state; code inspection independently confirmed the missing
within-way return. The checked-in deterministic sweep now feeds back the full
bridge state and checks the same out-and-back/hold/park path across repeated
sweeps.

The solver retains the *way* (beneficiary hint, moved window, axis and sign),
then searches from zero toward the checked endpoint to find the smallest
working offset from the moved window's true frame along that ray. The search
checks the moved hint and already protected hints at each probe. A clear layout
returns that offset to exactly zero. A branch is replaced only when no valid
result remains on it; a new branch is ranked from the displayed offset.
Periphery windows stay on their side, center-zone windows stay within their
zone, and vertical movement remains in the top/bottom region or the central
50% band.

Wanted-size upgrades are limited to `max(12 px, 20% of wanted diameter)` and wait
until drag or inertia ends. A failed incumbent with truncated work holds its prior target for
one frame. Retries use fixed front-to-back order, window-move candidates remain
nearest-travel first, and the visible-label subsearch keeps its separate
250 μs deadline. A deterministic work-count budget supplements the 2 ms wall
deadline in the solver tests. Easing has a 1000 px/s cap; reduced motion still
snaps. Pointer grab fractions include the displayed avoidance translation, and
the grabbed transformer is held steady until the explicit drag owns the move.

The earlier AMD test host rerun passed **170/170** deterministic checks and **15/15**
stipc checks. Review-2 found that the old parking assertion was invalid: before
the second drag, the fixture spread its windows into a non-overlapping grid by
IPC, and the parked window could become a widget. The claim that all five
offsets returned to zero is withdrawn; the live drag-through-cluster and
post-drag evidence below supersedes it. The earlier readings remain useful as
history but are not the current acceptance evidence.

The solver retains the *way* (beneficiary hint, moved window, axis and sign),
then searches from zero toward the checked endpoint to find the smallest
working offset from the moved window's true frame along that ray. The search
checks the moved hint and already protected hints at each probe. A clear layout
returns that offset to exactly zero. During movement a branch is replaced only
when no valid result remains on it; once settled, one bounded fresh-layout
check may choose a clearly smaller whole-layout arrangement if every previously
visible patch remains and no window's offset grows. Similar alternatives keep
the incumbent way. Periphery windows stay on their side, center-zone windows
stay within their zone, and vertical movement remains in the top/bottom region
or central 50% band.

Wanted-size and intermediate-size upgrades are limited to
`max(12 px, 20% of wanted diameter)` and wait until drag or inertia ends. A
failed incumbent with truncated work holds its prior target for one frame.
Each refresh has a shared 2 ms deadline, a 250 μs visible-label subsearch cap,
and at most two attempts per window for one unchanged layout. Although the
solver-level API carries results across slices, the runtime bridge currently
re-solves front-to-back on each pass and can starve rear windows in a dense
stack. Once the bridge reaches its pass bound, it stops requesting avoidance
ticks even if a rear window has only a fallback. Easing has a 1000 px/s per-update cap;
reduced motion still snaps. The pointer-grab path is intended to account for
the displayed avoidance translation, but the claimed shifted-window grab
result below was invalidated by review.

On the 2026-10-04 AMD test host rerun, the deterministic solver suite passed
**180/180**. Its 16-window solver fixture converged in **2** bounded slices;
the first slice completed **6** windows, both stayed within **1,800**
inspections, and the completed layout did no more work. That fixture exercised
the carried-progress API directly, but did not reproduce the runtime bridge's
per-pass restart behavior; the dense live stack below shows that this unit case
does not establish runtime convergence. The intermediate-size test produced a
checked 50 px badge with no movement beyond its 26.4 px upgrade cap. The forced
tiny-budget and zone-policy tests passed, including the optional P12 path that
steps just far enough past a zone boundary to fit a 48 px patch.

The real stipc regression passed **18/18** across **349 samples**. Five large
windows were dragged one pixel at a time through a cluster with attention
breathing on, then the front window was dragged by stipc to the top edge; the
other four true frames remained pairwise overlapping. There were **0 side
flips**, **0 held target changes**, and one 49.47 px replacement-way step, below
the 64 px cap. Peak search was **1.432 ms** and maximum per-solve work was
**9,642**. The bounded post-drag route check adopted one fresh whole-layout
solution; all five targets then matched the fresh solve within **0.002 px**.
The fixture's claimed y-shifted grab and **0 px** release/settle drift are
withdrawn. Review-3 found that its `drawn_frame` helper omitted the avoidance
transform: the pointer press landed at the window's true center, not the shifted
drawn frame. The supposedly grabbed window was never grabbed (its target stayed
at dy = -84 px). This run therefore verifies neither grabbing a displaced
window nor its drop behavior. The earlier invalid grid-based parking claim is
also not part of this result. Screenshots and the full trace are in
`build/window-avoidance-calm-test-host/`.

The 12-window exact-overlap load fixture passed **10/10**. All 12 minimum-size
hint badges stayed rendered, 9 windows had a checked ≥48 px visible patch, and
3 used fallback after the shared per-pass time budget expired. The pass
re-solves front-to-back, so rear windows repeatedly receive only leftover
budget; those 3 searches did not prove that no legal patch exists. The run is
not evidence for a P1 zone-boundary conflict. P1/P12 policy remains pending,
and dense-stack visibility is still incomplete. The
unchanged Window-mode layout stopped at **9** solves and **101** animation
steps, with no new solve or tick over the idle sample. Always-on avoidance
without hints used **11.20%** Wayfire main-thread CPU against a **9.60%**
same-layout no-hint baseline (**+1.60 percentage points**); Window mode with
hints used **15.60%**. Samples were 2.5 seconds each; system load average was
about **2.4 / 2.4 / 2.6**; this task launched no concurrent GPU benchmark.
The screenshots and state counters are in
`build/window-avoidance-load-test-host/`. P12 is not fully verified: the solver
must first distinguish timeout from completed no-room, and the user's P1/P12
zone-edge choice remains pending.

### Review-3 corrections and open follow-ups

- **Progress and outcome reporting:** carry useful search progress across
  bounded passes so a dense held layout eventually checks every window. Report
  budget exhaustion separately from a completed search that proves no legal
  patch exists. The current two-pass bound controls CPU, but a repeated
  front-to-back pass can starve the rear; P12 is not verified by a rendered
  fallback badge alone.
- **Nearby same-way alternatives:** the retained-way search can return a far
  answer when feasible positions along that way are non-contiguous. The review
  measured a remaining **306.4 px** slide after a **1 px** drag. Let a nearby
  alternative compete even while the incumbent way technically has a result,
  while preserving P11's side and way stability.
- **Shifted-window pointer grab:** fix the invalid `drawn_frame` fixture to use
  the actual transformed frame, press on that visible frame, assert the grabbed
  view identity, then verify pointer anchoring during drag and the result after
  drop. No shifted-window grab or drop result is currently claimed.
- **P12 peeking policy:** if the user chooses P12 over P1, cap zone-edge overshoot
  to the smallest necessary movement, restrict it to the window that lacks a
  patch, and define/test the always-on peeking strip (including how an Alt hint
  uses that strip). The current policy switch drops the zone limits without
  that cap or strip behavior; it does not address budget-starved windows.
  The user's P1/P12 choice remains open.

### Review-3 rerun and idle-tick regression check (2026-10-04, AMD test host)

The eight requested suites ran on `de2af42` in separate headless directories.
`windowing-test.sh` passed **102/102**, hang stress **10/10**, always-on stress
**42/42** (settled Wayfire CPU **6.3% of one core**), `widgets-test.sh` passed,
and the retired widget-morph suite passed **270/270**. `hint-visible-test.sh` reported
**83 passed, 2 failed**: a raised-stack circle did not remain inside the
reported exposed region, and no rear window received the fixture's expected
greater-than-100 px shift in the exact-overlap stack. The latter is a
budget-limited visibility failure, not evidence that the P1 zone boundary left
no legal patch.

`hint-avoidance-animation-test.sh` reported **14 passed, 1 failed**. In the
always-on mode round trip its targets and offsets remained unchanged, producing
**0 px** movement at both mode switches; the fixture demanded four intermediate
movement samples even though no movement was needed. The separate entry, exit,
new-window easing, setting-off easing and reduced-motion assertions passed.

`widget-hints-test.sh` first reported **217 passed, 11 failed**. Six failures
were stale 1.5×/3× badge sizes, and five were exterior attachments left at the
old widget width during the WK34 peek transition. The idle-tick change had
removed the only palette-file refresh wakeup and had stopped hint-anchor updates
while the widget morph timer was active. The bridge now watches atomic palette
file replacement and keeps hint stepping alive only while a widget presentation
transition is animating. The targeted AMD test host rerun then passed **228/228**;
both text-scale sizes and WK34 peek attachment checks pass. No avoidance solver
logic changed. Logs and screenshots are under
`build/review3-tests/test-host/` and
`build/review3-tests/test-host-artifacts/`.

## WP1/WP5 zone scale pins (2026-10-04, AMD test host headless)

`tests/zone-pin-test.sh` (needs `SCOTTLAND_HEADLESS_DIR`) first builds this checkout's plugin and
test helpers (`make test-hooks`) and refuses to run without them, so it never falls back to a
machine's dev-installed helpers; then it starts its own widget session and drives real stipc
Super/Shift drags, Esc, Shift+arrows and Alt hint presses. It covers: a Shift pin in the left
periphery (0.48, where the zone scale is 0.85) restored with its spot after a cycle to the center,
drawn toward the pin from the first frame with no change after landing; the same without a pin;
no leak to the right periphery; pins kept across a marked reload; the pin cleared on becoming a
widget and a widget dragged off its rail following its zone; hint keys periphery -> center ->
widget -> periphery in one hold, periphery -> center -> periphery, and a WK15 double tap to the
rail then rail -> center -> periphery, each restoring the spot and pin; Esc on a plain drag of a
pinned window (spot and pin back, and still restored by a later cycle), Esc on a Shift drag over
the rail (the window, not a widget, with its pin), Esc on a Shift drag of an unpinned window (no
pin); a Shift+arrow pin recorded and restored; and a remembered spot moved into the center by a
wider center zone returning at 100%. `tests/windowing-unit.sh` covers the pure memory rules
(`remember_spot`, `remembered_pin`, `valid_pin` in `window-memory.hpp`), including the clamp.

| Suite (AMD test host, isolated checkouts) | Branch | Before |
|---|---|---|
| Windowing unit | 194 passed | — |
| Zone pin real input | 32 passed (twice, from a checkout with no prebuilt helpers) | `bc71c66`: 27 passed, 5 failed (all Esc checks and the widget pin clear); origin/main fails the pin restore itself |
| Windowing end-to-end | 102 passed | origin/main 102 passed |
| Widgets | all passed | — |
| Present (L30) | 0 failed | origin/main 0 failed |
| Drag coast | 25 passed, 2 failed | origin/main: the same 2 hint-avoidance failures |
| State regressions | stops at the late-widget fixture | origin/main: stops at the same point |
| Retired widget-morph suite (historical) | 262–269 of 270, timing checks vary by run | origin/main 266–270 of 270, run side by side under the same load |

The AMD test host carried a load average of 11–16 from concurrent workloads during the widget-morph runs;
its failures are timing samples that differ from run to run on both builds, and no pins occur in
it. No live session on daily Intel desktop or AMD test host was installed into, reloaded or used; nothing ran on
daily Intel desktop.

## WK37/WK38 validation (AMD test host headless, 2026-10-04)

Historical pre-tint validation only: these outline/occlusion results predate the 2026-10-07
replacement ruling and do not verify the current tint layer or its converted real-input suite.

`tests/hint-outline-test.sh` builds this checkout's plugin and test helpers (`make test-hooks`),
refuses to run without them, and runs three isolated headless sessions on AMD test host with real stipc
Alt holds, arrows, hint keys, drags and pointer input on Scottland Settings; grim screenshots
and state stay under `build/hint-outline-evidence`. All 48 checks pass (40 + 3 + 5):

- A 380×260 window under a 620×470 front window is 20% visible (the plugin's figure matches an
  independent measure of the displayed layout within 0.03) and gets the outline; 44/44 edge
  samples inside the front window show its opaque hint color, none before Window mode or after
  release. Front and uncovered windows get none; pixels 8 px inside the ring are front content.
- Corners are antialiased: blended pixels between the hint color and the content at the corner
  (26 at 1×; 53 device pixels at 2× scale, where the ring is 4 device px thick).
- During a hold: raising the rear window with its hint removes the outline, raising the front one
  restores it; arrow pushes that move the cover off clear it live. Esc with Alt still held clears it.
- A scaled (0.65) periphery window is outlined on all four edges of its drawn frame.
- With a fullscreen window in front, the windows under it are outlined over it; it is not.
- Always-on avoidance outside Window mode computes no occlusion (fraction stays 1) and draws nothing.
- A widget card counts as cover: a window wholly under a rail card measures 0 and is outlined.
- On the second, offset output of a two-output session the ring lands on its window.
- With Settings open, 32/32 outline samples under the panel show the hint color.
- The pass's longest run was well under 1 ms; one pass hit the shared deadline and resumed with
  the right result. Unit: a whole pass over 50 overlapping windows took about 0.1 ms (the < 2 ms unit assertion was removed 2026-10-04: timing belongs in a performance lane, [tests-todo.md](tests-todo.md)).
- WK38: the slider set 0, 7 and 20% live, before Save; against the same pixel just before each
  hold, 0% left it unchanged, 7% tinted it and 20% gave the 7% tint scaled by 20/7 within 4/255
  per channel. Moving the slider to 30% while hints showed retinted at once.

`tests/windowing-unit.sh` covers the occlusion measure (189 checks).

## WK13 / WK31 peeking strip (2026-10-04, both test machines headless)

Fable's peek-strip design, with the user's decisions 1–9 overriding it where they differ, replaces the
exposure solver (`expose_window_hints*`, ways, branches, the zone-overshoot switch and
`visible_label`) with `core/plugin/src/peek.cpp`. The review-3 follow-ups above are closed as
follows: progress is real (a pass resumes at the next window; no give-up state; F-A); a nearby
alternative always competes while live, and the at-rest rule takes the least offset (F-B, the s1
fixture is unit test 7); the zone-overshoot switch is gone and the displayed-center zone limit is
exact (F-D). The shifted-window grab (F-C, decision 9) is WK27, verified in the section below.

| Check | Result |
|---|---|
| `tests/peek-unit.sh` | **55 passed** on the ARM and x86 test machines: nearest-offset basics and interior gaps, both strip orientations at text scale 1 and 1.64, 2,000 random layouts against an integer brute force (exact, feasible, honest no-room), zone limits and anchors, the ladder, live calm sweeps, review-3's s1, tie flips, return to zero, dense stacks with 1,800-unit slices bit-identical to one slice, sustained change, determinism, hint placement and collisions, and the the daily machine engram case |
| `tests/peek-strip-test.sh` | **40 passed** on the ARM test machine and on the x86 test machine, real input: rear windows of a three-window stack show a 24 × 100 pt strip of their own color in screenshots at text scale 1 and 1.64 and at 35% zone scale; Window mode gives full or minimum hint room clear of front windows, or (no room) the strip hint over the front edge; Alt up returns every window to its peek offset within 1 px; 300 one-pixel drag steps stay within the 1000 px/s easing cap with no reversals; post-drag targets equal a fresh solve; dense 12- and 16-window stacks hide nothing (shipped goo look) and every rear window shows a full strip; settled layouts stop solving and ticking in both modes; a periphery window's displayed center stays in its zone; a window with no room stays put and shows its hint; the engram case in both variants |
| Other suites (ARM test machine, merged with origin/main and grab-peeking-window) | `grab-peek` 299, `hint-front-center` 28, `hint-visible` 85, `hint-avoidance-animation` 15, `hint-avoidance-always` 42, `hint-outline` all parts, `hint-style` 53, `windowing` 102, `hint-avoidance-hang` 10, `widget-hints` 228: all passed. Expectations that described the replaced solver were updated to the decided behavior (Window mode nudges for full hint room; hint sizes follow the room's rung; easing judged by the compositor's own 1000 px/s cap) |
| Settled CPU (`hint-avoidance-always`, attention breathing on) | 17.3–20.0% of one core on this branch vs 12.0–15.3% on origin/main, the ARM test machine shared with another agent's tests. Instrumented: 0 avoidance solves during the 3 s sample on both, and fewer hint ticks on this branch (11–22 vs 34–35), so the gap is not avoidance work; its cause (likely the goo drawing a different peek layout) is not yet established |
| P8 | worst avoidance refresh 0.99 ms on the ARM test machine and 1.63 ms on the x86 test machine across the real-input suite; a 16-window pass is 8,934 units, one slice; 30 random windows 46,477 units (0.45 ms on the ARM test machine) |
| Slice calibration | 117,600 units/ms on the x86 test machine (loaded), 138,600 on the ARM test machine: `peek_slice_units` = 170,000 (the calibration block was removed from `tests/peek-unit.cpp` 2026-10-04; it returns as a benchmark, [tests-todo.md](tests-todo.md)) |

Measurement notes: strips are measured from screenshots with the goo's shine, relief and overlap
film at zero (their light bands change a 24 px strip's color); the shipped look is checked for
"nothing hidden". With the goo off, the per-window halo fallback draws a translucent rim about
10 px wide over the strip of the window behind it; the strip is still visible through it.

Review follow-ups (Fable's review, 2026-10-04), after merging main with pairing (WK36), rail spread,
Super+M modes and the grab (WK27), on the ARM and x86 test machines:

- **Pairing re-joined:** pair members are anchored in the peek engine like the focused window, and
  the pair is part of the avoidance signature. `tests/pairing-test.sh`: 89 passed (one screen) and
  17 passed (two screens) on both machines, including the covered window peeking within the hold;
  `tests/pairing-unit.sh` 51.
- **Settled CPU:** `tests/hint-avoidance-always-test.py` now samples only once the goo reports
  asleep, asserts avoidance does no work meanwhile, and records the breathing area: 2.7% (ARM) and
  2.0% (x86) of one core asleep, 11.7% / 6.3% just after the attention wake; breathing 5
  rectangles, 114,498 px². The earlier "settled" number was the goo's wake-up.
- **Full-hint rung with real input:** the three-window fixture can't get full room (its 900 x 600
  front window leaves 60 px above and below, and full room at the sides would carry the rear
  window's center out of the center zone), so minimum room was right there. A new case with a
  narrower front window reaches `full` with a full-size hint clear of the front, at text scale 1
  (132 px, 92 px move) and 1.64 (216 px, 182 px move). The size check now checks each rung's size.
- **External responsiveness:** during a 200-step live drag over the dense 12- and 16-window stacks a
  second connection pings the compositor: worst 32 ms (ARM) and 7 ms (x86), p99 13 / 3 ms. Window-mode
  entry in `tests/pairing-latency.py`, worst of three runs each on the ARM machine: 51, 37, 7 ms
  here against 18, 22, 49 ms on main: no difference beyond noise.
- **P8:** one refresh reached 2.12 ms during the 16-window live drag (the slice pauses at its
  deadline but may overrun by one query), so the peek slice now pauses 1.5 ms into the refresh:
  worst refresh 1.47 ms afterwards.
- **Reload rehearsal:** `tests/peek-reload-rehearsal.py`, from a session on main `f3ba4c5` with
  widgets on both rails and a peeking stack, swaps in this plugin as `scottland-reload` does, then
  again with Window mode held: 7 passed, the session alive, no crash in its log.
- Whole suites on the merged build (ARM): peek-strip 46, grab-peek 298 + 1 (the client-move case;
  it then passed 3 of 3 alone here and failed 1 of 3 on main the same way: an intermittent case in
  main), hint-follow 14, hint-front-center 28, hint-visible 85, animation 15, outline, style 53,
  windowing 103, hang 10, widget-hints 193, always-on stress 44; peek-unit 55, windowing-unit 126.

## WP4/WP8 cycles reach the periphery (2026-10-04, AMD test host headless)

The user's report, on main `a4dd1b2`: keyboard cycles rarely landed windows in the periphery. Recon on
AMD test host (real stipc drags and Alt hint presses, reference zone settings) reproduced both observations on
`a4dd1b2` and on `zone-scale-memory` `1b1c6a0` alike:

1. A drop clearly inside the center kept the periphery memory, as it should. A drop just past the
   center zone's edge, where the window still shows at 100%, was recorded as the periphery: the
   loop then went center (100%) -> widget -> that edge spot (100%). The reference session had one such
   memory (window 52: right periphery at x 1666 on 2560, 2 pt past the edge; the log shows the
   drag that put it there at 11:19 AM PT).
2. A window never in the periphery, cycled there, landed 47 pt past the edge at 94% for every size
   (the WP4 5% point on the reference curve), most of it over the center zone, drawn at 0.943 while its zone
   scale was 0.941 (the target came from its center before pixel rounding).

`tests/cycle-periphery-test.sh` (needs `SCOTTLAND_HEADLESS_DIR`) runs a 2560x1600 headless output
with reference zone settings from layout.ini (center 30%, rail 1.9%, softness 40 pt, curve
`0:0.997 0.041:0.779 1:0.255`) and reference-sized windows (1179x1051): the edge drop on both sides and
a drop well inside the center, the WK7 loop and single presses in fresh holds; fresh periphery
cycles for a small, a reference-sized and a wide window and among other windows; and an old periphery
memory that a wider center zone puts in the softness band.

| Suite (AMD test host, isolated checkouts) | This branch | Before |
|---|---|---|
| Cycle periphery real input | 25 passed | main `a4dd1b2` and `1b1c6a0`: 14 passed, 11 failed (every check above) |
| Zone pin real input | see the follow-up below | — |
| Windowing end-to-end | 102 passed | — |
| Cycle overshoot | 79 passed | — |
| Hint avoidance always (stress) | 42 passed | — |
| Drag coast | 25 passed, 2 failed (hint avoidance during keyboard coasts) | `1b1c6a0`: the same 2 |
| State regressions | stops at the late-widget fixture | `1b1c6a0`: stops at the same point |

Not yet run on a live screen session; nothing was installed or reloaded on AMD test host or daily Intel desktop, and
nothing ran on daily Intel desktop beyond read-only queries of the user's live state.

Follow-up after review (2026-10-04): a window Shift-pinned at full size and parked at the side was
read as the center (its pin is above 95%), so its first hint press shrank it in place, dropped the
pin and overwrote its center memory. Only an unpinned window in the softness band reads as the
center now; a pinned side window is always a periphery window. `tests/zone-pin-test.sh` adds that
case (a full-size Shift pin aside: periphery memory with its pin, center memory untouched, out to
the center at 100% and back to the pin, and the loop through the widget). Run side by side on
AMD test host with origin/main `2bf738e` (main ships zone-scale-memory but not WP8):

| Suite | This branch | origin/main `2bf738e` | Branch before this fix |
|---|---|---|---|
| Zone pin real input | 37 passed (three runs; one other run stopped at the older widget-drag step when the widget's view was not listed yet, under parallel load) | 36 passed, 1 failed: the reversed settings-change edge, as intended | 33 passed, 4 failed: every full-size pin check |
| Cycle periphery real input | 25 passed | 14 passed, 11 failed | — |
| Windowing end-to-end | 102 passed | — | — |
| Cycle overshoot | 79 passed | — | — |

Follow-up, fresh periphery spot (the product owner's ruling, 2026-10-04): the innermost fresh spot now hangs up
to a quarter of its scaled width into the center zone instead of clearing it; the placement routine
keeps it off center windows. With reference settings on ARM test host (headless, real input), landing scales:

| Window, nothing else open | This change | Clear of the zone (before) | main `1bdbe57` |
|---|---|---|---|
| 301x181 | 0.818, hangs 24% | 0.723 | 0.941 |
| 1179x1051 (reference terminals) | 0.624, hangs 25% | 0.513 | 0.941 |
| 1601x1121 | 0.575, hangs 25% | 0.467 | 0.941 |

Beside a center window whose edge is at the zone's edge it lands at 0.516, touching but not covering
it; beside a center window wider than the zone (its edge 206 pt into the periphery) at 0.426, clear
of it. `tests/cycle-periphery-test.sh`: 28 passed (the branch before: 24 passed, 4 failed, the
quarter-hang checks; main: 16 passed, 12 failed). Side by side with main on ARM test host: zone pin 37
passed (main's own copy of that suite: 32 passed), windowing 102 and cycle overshoot 79 passed on
both.

## Grabbing a peeking window (WK27, peek-strip decision 9; 2026-10-04, ARM test host + AMD test host headless)

The user's report (main 2bf738e, window avoidance always on): drag a window over a periphery window
so it peeks, then drag the peeking one; its goo is offset from it by about the peek. Reproduced
with real input. The drag transformer sits inside the avoidance-offset transformer and keeps the
grabbed point under the input from the drawn box, so the offset was applied twice while dragging
(center case: peek dy −143, window drawn 143 px above its goo). The goo, which composes only the
transforms inside the drag, stayed where the window had been drawn, and on release the window
jumped back to the goo. Separately, with goo on, a peeking window's halo was hit-tested against
its true position (frame-local point vs goo islands in screen space), so its drawn halo could
not be grabbed at all; hover tracking had the same mismatch. A touch hold also focused the window
on touch-down, which eased it home during the hold, so the lift grabbed it somewhere else.

Fix: every drag start (`note_drag_start`, which all paths reach) folds the offset into the true
geometry (`commit_grab_offset`). Its zone is kept (P13), and Esc, memory and the grab fraction
read the position just committed (`placed_geometry`, since Wayfire applies moves at the next
idle). The halo hit-test maps the point to where it is drawn (`frame_t::presented`), and hover
maps the other way (`unpresented`). A pending touch hold holds the offset.

`tests/grab-peek-test.sh` (headless, goo and always-on avoidance; `goo-state` now lists each
island's rect for test models) puts a 520×360 window completely under a 760×540 one, grabs it on
its visible strip and drags it with real stipc input: Super-drag, Super+Shift, halo press, touch
hold, halo touch, three-finger swipe and client move request. It runs in the left periphery, the
center, sideways in the right periphery (leftward peek, dx committed) and the center (leftward),
plus an uncovered periphery control. Each sample compares grim pixels of the window's color
with its goo island, its scene rectangle and the input point. Then it taps the hint in Window mode.

| Run | Result |
|---|---|
| Unfixed main + telemetry (ARM test host) | 95 passed, 69 failed: every peeking drag path fails (goo 117–143 px off the window, a jump at the grab and at the drop); controls and hint tap pass |
| Fix (ARM test host, aarch64) | 299 passed, 0 failed |
| Fix (AMD test host) | 299 passed, 0 failed |

The grabbed point keeps its fraction of the drawn box exactly in the center. In the periphery it
creeps by up to ~0.016 as the window rescales (the fraction is kept on the box with its fixed
halo margin); the uncovered control does the same, so that is existing drag behavior.

Regressions on the fix (AMD test host headless): `live-drag-test` 11/0, `hint-avoidance-always-test`
42/0, `hint-avoidance-hang-test` 10/0, `goo-test` 50/0, `goo-overlap-hover-test` 28/0,
`hint-front-center-test` 28/0, `drag-coast-test` 27/0 in three of four runs (one run missed the
keyboard-coast re-solve, a Window-mode push with no grab; the unfixed baseline passed its one run). `hint-avoidance-animation-test`
fails one check ("ease across both Window mode toggles") on the fix and on unfixed main alike.


## Covered windows that did not peek (P12; 2026-10-05, the test machines, headless)

The user's report on the live build: several times a smaller window completely covered by another
window did not peek. `tests/peek-miss-test.sh` gives each client one solid color, covers a window by
a real Super+drag after each thing that could have happened before, and judges visibility from
captured pixels (a strip of the covered window's color, at least 24 x 100 pt or its own size in a
smaller dimension) while the cover is held and after the drop. It also checks that the covering
window stays where it was dropped (P14), that the covered window's real geometry is unchanged (P3)
and that its displayed center stays in its zone (P13). Readiness is polled with deadlines that fail
with the last observation; the solo and pair preconditions are asserted. It does not use the drag
audition (being removed).

| Case | main | This change |
|---|---|---|
| Unfocused; previously focused; the cover soloed; the covered window grabbed while peeking; a coasting drop; a click right after the drop; periphery | shows a strip | shows a strip |
| Covered window soloed first (WK35) | **0 pixels** held and dropped | strip |
| Covered window paired first (WK36) | **0 pixels** held and dropped | strip |
| A window dropped under a widget card, then another window clicked: unfocused under the card | strip | strip |
| The focused window dropped under a widget card, after its hold above the widgets ends (L29) | 0 pixels | 0 pixels: the focused window does not move (WK13); not yet decided |

Causes:

1. The solo window and pair members stayed anchored until they moved (so did a window dropped to
   accept an audition), and the peek engine gave an anchored window no room at all, so covering
   one later hid it completely.
2. When a dropped window's hold above the widgets ended, nothing asked window avoidance to look
   again: the layout was settled, so no solve ran, and its answer stayed "visible" (from when the
   window was above the card) while the card covered it. This is why the plugin's visibility
   answer disagreed with the pixels.

Fix: per the product owner's ruling (2026-10-05: peeking is temporary and never moves a window's true location,
so it never violates "stays put"), solo, pair and audition anchoring is removed; the focused window
(the dragged one during a drag) still never moves. While window avoidance is active, any change to
the scene's stacking or enabled state requests an avoidance check (it re-solves only if the layout
signature changed).


### Peek review recovery verification (2026-10-05)

With the pending focused-window policy commit excluded, the authorized review fix builds
and passes the revised peek regression (53/0 across eleven real-input cases), pure peek
checks (57/0), and one-output outline/tint regression (45/0). The widget coverage oracle
uses a distinct known client color with tint disabled: exposed client pixels remain,
card-covered samples contain none of that client color, and outline edge pixels appear
only in the mostly-covered fixture. Both above-half and below-half cases are required.
The glossy surround is excluded from the client-identity requirement; the geometric
coverage telemetry remains a separate diagnostic. The old single-reference color sample
was invalid when it landed on the glossy surround. Physical-display verification remains
pending. The focused-window behavior choice is still isolated in a separate top commit
and is not approved by these results.

## WK41: hints appear once settled (2026-10-05, the ARM test machine headless)

**Cause.** A hint was created as soon as its own offset, the offsets of the windows in front of
it and every widget's offset equalled their current targets, and removed whenever one of them
stopped doing so. Two things made "current" stale at entry, so hints were drawn, removed by the
next result, and drawn again once that had eased:

1. *Widgets expanding for Window mode (WG16).* Collapsed widgets expand over the next few hundred
   ms (client redraw, then the 0.36 s bounce). Each step changes the widget's drawn frame, which
   re-solves avoidance: the vertical widget-hint declutter (which also avoids the side windows'
   hint anchors) moves a widget by a few px and back, and windows behind widgets get new targets.
   Every window hint requires every widget to be settled, so the front window's hint, drawn at
   entry, was removed within 100–200 ms and drawn again 0.4–0.6 s later. Widget circles were
   drawn beside the collapsed widgets and slid out as they expanded.
2. *A sliced avoidance pass (WK13, P8).* Windows the entry pass has not reached yet keep their
   previous targets (always-on peeks, or zero), equal to their offsets, so their hints were drawn
   there and removed when the pass reached them. The daily machine's telemetry shows sliced passes
   are rare (12 deadline hits in 24,655 solves), but they happen.

**Review revision** (2026-10-05; pre-tint outline behavior). The saved global creation gate has been replaced with per-output and per-hint input keys. The current pass must have visited the hint, and its own input and foreground dependency inputs must still match that snapshot. Focus, anchors, live motion and work-area geometry are scoped to the output; an unrelated rear-window change does not invalidate an already computed front hint. Widget declutter uses every anchor on its output, so a foreground widget remains a dependency of windows behind it. Circles wait for their dependent motion/offsets; at that time outlines additionally waited for the finished occlusion measurement. The revision builds and passes the four revised recording scenarios on the test machine; those outline-specific results do not verify the current tint layer.

**Review fixes** (2026-10-06). Three dependency-key defects found by the adversarial review:
(1) the key's front-to-back sort indexed the stacking map with `[]`, inserting views the stacking
loop skips (a Wayfire-minimized window, a widget slid away while a window is full screen) at rank
0, so the solver then treated that invisible view as the frontmost obstacle and cover, peeking
windows away from empty screen with a WK37 outline; every read of the stacking order now uses one
lookup that ranks missing views last, as main did. (2) A change to one output's own key alone
(zone widths, work area, that output's live state) never requested a solve, so its hints stayed
withheld until something global changed; each output's key is now part of the solve request.
(3) A widget circle waited only for the other widgets, though widget declutter relaxes every
anchor on the output; it now waits for every hint on its output to stop moving.
The 10-07 ruling sets the per-screen rule: a glide on one screen switches only that screen to
live window avoidance, not all screens. The current 0.3 source computes live state separately for
each output and passes that state to that output's solver. The existing unrelated-output check
verifies that a hint on a quiet output can appear while another output glides; it does not verify
that only the gliding output switches to live avoidance. Per-screen behavior therefore remains an
open 0.3 acceptance obligation. This documentation records the policy and evidence status; it makes
no behavior change. WK13 is the invariant.
`tests/hint-minimized-obstacle-test.sh` (the review's reproduction): a window fully covered by
another, which is then minimized, must be drawn at its true place in Window mode (pixels of its
known color, real Alt). On the x86 test machine (2026-10-06): b20c589 plus the test fails 3/1 (R
drawn 189 px above its true place, `moved`, outline drawn); the integration branch passes 4/0 (R
at its true place within 1 px, `visible`, no outline). The four-entry recording suite passes
128/0 and the unrelated-output probe 2/0 on the integration branch.

**Test.** `tests/hint-settle-test.sh` (WK41) retains four real-input entries (always-on avoidance on/off, whole/sliced solve), with recordings from before Alt until all hints settle. The oracle calibrates absence against a pre-entry screenshot, detects the first four thick letter pixels above that noise, and requires continuity from that first visibility. A 20,0,100,100 sequence now fails rather than starting continuity at half the final count. Known-color pixels on straight outline edges are separately checked for first visibility, final presence and continuity. A fixture lacking any final outline fails. Bounded socket I/O, an outer hang deadline, signal handling, independent cleanup and wait-after-kill protect failure paths. The revised suite passes 128/0: four entries, seven hints each, with independent final-presence and continuity checks for the two outlined windows. `tests/hint-unrelated-motion-test.py`, run inside an owned two-output session, passes 2/0: after focus/present fixture setup, a quiet output recreates its hint while a captured client on the other output continues its glide. Movement and letter presence come from pixels. Recorder frame loss and appearances below four measurable pixels remain limits. Dependency validity review, cleanup failure-injection regressions and physical-display verification remain pending. An explicit `SCOTTLAND_TEST_RECORDER` path permits a privately built recorder without installing it. A CPU-only control through the actual pixel detector and judge accepts generated 20,100,100 letter-pixel frames and rejects generated 20,0,100 frames at the blank second frame; this tests the oracle, rather than product rendering. The new unrelated-motion shell wrapper has syntax validation; its equivalent owned-session commands were used for the runtime result.

**Historical results, before this review revision** (the test machine, shared and loaded, headless). The unfixed commit fails
`hint-settle-test` 101/15: the front window's hint goes and comes back in three of the four entries,
and the widget circles are drawn before their widgets settle (an earlier run with the fix's rule
switched off also showed the sliced pass's stale side-window hints: drawn, removed, drawn). With
the fix it passes 116/0 in every run (three). Measured from Window-mode entry: before, the widget and
front hints showed at 1–33 ms, the front one vanished at 100–185 ms and came back at 400–610 ms;
after, every hint appears once, at 436–650 ms, with nothing removed. Run side by side with the
unfixed commit, unchanged: `hint-pop` 19/0, `hint-front-center` 28/0, `hint-outline` 47/0,
`hint-visible` 85/0, `hint-follow` 28/0, `hint-style` 53/0, `hint-avoidance-always` 44/0,
`hint-avoidance-animation` 15/0, `hint-avoidance-hang` 9/0, `widget-hints` 193/0, `windowing` 103/0,
`peek-strip` 45/0, `grab-peek` 299/0, `pairing` 107/0, `cycle-overshoot` 79/0, `cycle-periphery`
28/0, `zone-pin` 37/0, `goo-dye-strength` 16/0, `key-layers` 59/0. `window-double-tap` misses one
human-timing check under load (601 ms; the unfixed commit missed two), and `widget-repeat`'s
Ghostty race cannot run there (no Ghostty), on both. Not yet seen on the x86 test machine, which
was unreachable, nor on a physical display.


## Pairing preserves peripheral memory (2026-10-06)

The user's ruling: "going into pairing mode does NOT overwrite a window's saved position
in the periphery." (WK36, WP1.) Pair fitting can put a window's center in a side zone
and apply a pairing scale pin. That fitted position must not replace a real peripheral
visit. Per-window placement provenance prevents peripheral memory writes while the
geometry, output and scale pin still match the fitted placement. It does not depend on
the pair's avoidance anchors or the partner staying put. A subsequent ordinary changed
placement, or a real drop even in place, can establish its own memory. The provenance
travels with the existing atomic model handover. Pair fitting and the existing hint
cycle order and destination rules are unchanged.

`tests/pairing-periphery-test.sh` establishes left and right memories with real Super
drags, pairs through an unfocused hint hold, then cycles each participant back through
the existing center/periphery transitions using real keys. Its pass criterion is the
restored client geometry from Wayfire's window-rules view list, compared with geometry
captured immediately after the original drop; saved-memory telemetry is only diagnostic.
Four scenarios cover a scaled wide pair, an unscaled pair, an owned marked same-build
reload, and a new real drop that must become the memory while leaving its partner's old
spot intact. The regression passes 17/0 on the test machine; unchanged main fails all
four restore assertions in the first two scenarios (4/4). Pairing unit checks pass 51/0.
The first owned reload attempt caught a strict integer read of floating-point geometry
in the new handover record; the reader was corrected and the final reload scenario
passes. The existing pairing regressions also pass: 90/0 on one output and 17/0 on two
outputs, including widget, fullscreen and touchpad paths. These results use real input
in isolated headless sessions; this change has not been installed on a physical session.

## Pairing makes both windows opaque once (2026-10-06)

The user's ruling: "can we make it so when paired neither of the paired windows is translucent,
like a one-time override. dragging the window or otherwise repositioning it/manipulating it
doesn't continue this lock." (WK36, A14; the decision at the edges is under *Opaque once* in
the pairing section.) `apply_opacity` gives 1.0 to a window still exactly in its recorded
paired placement (geometry, output and pair scale pin, the record WP1 already keeps) and not
being dragged; pairing re-applies opacity once the record is written. No new state.

`tests/pairing-opaque-test.sh` judges opacity from pixels: each window is a solid-color GTK
client, and its opacity is estimated against the same pixels captured before any window
mapped (samples another frame covers are skipped). Every opacity setting is below 1, so
any opaque result is the pairing's. Two scenarios, a scaled pair formed from two windows
dropped in the periphery and an unscaled pair formed beside the center zone, each check:
both translucent before pairing; both 1.0 right after a real hint hold, with Alt still held
(Window mode's 0.9/0.6 would apply otherwise) and after Alt release; a real Super-drag
returns the dragged window to its ordinary value while its untouched partner stays 1.0. The
first scenario then selects the partner by its hint (focus, no move: still 1.0) and cycles it
by its hint (ordinary value); the second holds the partner in a real drag (ordinary value
mid-drag), returns it with Esc to its pair spot (1.0 again, L27), then drags it (ordinary
value). A never-paired bystander keeps its ordinary value throughout. 35 checks pass on the
test machine (two consecutive runs, isolated headless sessions); on 230ed04, before this
change, the same test fails exactly the 12 checks that expect 1.0 on a pair member and
passes the other 23. The existing suites still pass on this branch: `pairing-unit` 51/0,
`pairing-test` 90/0 on one output and 17/0 on two, `pairing-periphery-test` 17/0.

Found along the way, not changed here (both are the same on 230ed04):
- A window just dropped by a Super-drag can keep the opacity its last drag motion computed:
  dropped to the right of the center zone (zone `continuous`) it reported and showed 0.8,
  the center's focused value, instead of the side's 0.7. The test judges that window only as
  translucent before pairing.
- `tests/translucency-test.sh` fails its first check on both builds (6 runs: A 0.4, B 0.8,
  so its click focused B); one earlier run on 230ed04 passed.
