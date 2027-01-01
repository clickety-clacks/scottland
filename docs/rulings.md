# Product rulings

A dated log of product decisions in the product owner's terms, with each decision linked to its specification. Use it to
review product policy; the linked row records implementation and acceptance for its target. When the user
rules on something, add it here in the same change that updates the spec. Principles (P-rows) live in
[core/INVARIANTS.md](../core/INVARIANTS.md); feature rows in the docs named below.

Started 2026-10-04; earlier rulings from 2026-10-03/04 are back-filled from the session record.

## Omarchy reload and screen sharing

| Date | Ruling | Where |
|---|---|---|
| 10-07 | Scottland reload restarts the session's Hyprland shim and existing Omarchy shell together so the bar and menus reconnect. | O34 |
| 10-07 | Screen sharing keeps xdg-desktop-portal-wlr's slurp chooser; the user selects a screen by clicking it. | AG02 |

## Omarchy solar compatibility

| Date | Ruling | Where |
|---|---|---|
| 10-10 | Omarchy sessions require Sunlight and network lookup opt-in for missing/unset settings, preserving standalone Core/Settings defaults and explicit choices; preserve the existing solar timer and user configuration until explicit opt-in. The earlier requirement to gate application on live producer freshness was superseded by the 2026-10-20 transition policy. | O18; S21 opt-in defaults |

## Sunlight transition scheduling

| Date | Ruling | Where |
|---|---|---|
| 2026-10-12 | Sunlight schedules actual sunrise and sunset boundaries. A manual choice holds until the next boundary; first enable, re-enable and one current-period catch-up after sleep/reboot are the only immediate applications. Persist one transition record so an acknowledged boundary is not replayed, and keep the existing solar.ini control and stock Omarchy timer/configuration unchanged. | A15, S21, O18; `scottland-sunlight` package |
| 2026-10-20 | A manual Omarchy theme and wallpaper stay selected through the current solar period. At the next actual sunrise or sunset, restore the destination period's remembered theme and wallpaper, or apply its configured day/night mapping when no choice is remembered. Deliver each change through the acknowledged core transition; do not replace manual choices between boundaries. Preserve explicit opt-in, the stock timer and user configuration. | A15, S21, O18 |

## Omarchy theme memory

| Date | Ruling | Where |
|---|---|---|
| 2026-10-09 | Remember the last user-selected theme independently for the light and dark solar periods. At the next real transition restore that period's choice, with matching Watercolor Dream fallback when unset; polls and restarts must not undo a manual choice. Observing a choice must not itself apply a theme or learn an automatic application as a manual choice. Preserve explicit Sunlight opt-in and existing timer/configuration. | O18; `docs/omarchy-theme-memory.md` |

## Principles

| Date | Ruling | Where |
|---|---|---|
| 10-03 | Object permanence: a window stays on the side where you put it; automatic layout may shift it within that side, never across. | P1 |
| 10-03 | Move only what has to move, as little as it has to. | P2 |
| 10-03 | Temporary moves are temporary; avoidance offsets return. | P3 |
| 10-03 | Layout changes come only from explicit requests, never as side effects. | P4 |
| 10-03 | Offer, then commit: a suggested rearrangement shows the real result; finishing accepts, continuing refuses; an outright request (a key) commits with no undo. | P5 |
| 10-03 | Windows that came from the center outrank the periphery, but push only when they'd otherwise land noticeably smaller. | P6 |
| 10-03 | Space between windows is for looking good and is the first thing given up. | P7 |
| 10-03 | Scottland never freezes the pointer; long work goes off the main loop or into bounded slices. | P8 |
| 10-03 | Scottland defines mechanisms; Gooarchy flavorings curate what ships. | P9 |
| 10-03 | No silent overrides: replacing anything the user had is reported with what, now and why. | P10 |
| 10-03 | Automatic movement is calm: small input change, small movement change; no oscillation or cross-screen jumps. | P11 |
| 10-03 | Nothing is ever completely hidden; window avoidance exists for this, the hint is the yardstick. | P12 |
| 10-04 | A peeking window may hang past its zone edge but never moves into another zone; if it still can't peek, only its hint is placed where it can be seen. | P12 |
| 10-04 | The user puts windows in zones; nothing automatic moves a window into another zone, not even visually. | P13 |
| 10-04 | The user always wins: what the user places ends up exactly where they put it; everything else flows around it (no settling the dropped item). | P14 |

## Window avoidance and peeking

| Date | Ruling | Where |
|---|---|---|
| 10-03 | It's called window avoidance, not hint avoidance. | WK13, Settings |
| 10-03 | "Look far apart, then go deep" applies only to searching for a hint spot, never to choosing where a window moves; windows never avoid by moving to the other side. | WK13, WK31 |
| 10-03 | Keep continuous motion during drags (no pause-then-glide). | WK13 |
| 10-03 | One engine, two tests: always-on peeking needs a strip; on Alt, hints get room. | P12 |
| 10-04 | Peek strip: at least 24 pt deep and about 100 pt long; pt are logical points (independent of display scale, not shrunk by zone scale) and grow with the system text size. | WK13 |
| 10-04 | Peek through whichever edge needs the smallest move; interior patches count. | WK13 |
| 10-04 | Peeking direction is best effort: prefer peeking toward the window's position relative to the one covering it; if that's not possible any direction is fine, bottom included. No hard top/bottom limit. | WK13 |
| 10-04 | Entering Window mode, windows are nudged so each hint gets full room, best effort; overlap the front window only when there's no room. | WK13 |
| 10-04 | The frontmost window's hint is always at its exact center. | WK31 |
| 10-04 | Grabbing a shifted (peeking) window keeps it exactly where it's drawn, which becomes its real position; selecting it by tapping its hint in Window mode instead brings it to its true position. | WK13, WK27 |
| 10-04 | In Window mode, a mostly occluded window gets an opaque hint-color outline, in its own layer above all windows. (Superseded 2026-10-07 by the Window-mode tint layer in WK14/WK37.) | WK37 |
| 10-04 | Window-mode tint strength is a setting. | WK38 |
| 10-07 | per-screen: a glide on one screen switches only that screen to live window avoidance, not all screens. | WK13 |
| 2026-10-06 | There should be a settings slider for opacity of the background behind hint letters. | WK42, S23 |
| 2026-10-06 | "why does 100% mean 21% that makes no sense"; "it should set both. having them different is a bug." The slider is the absolute opacity of the background behind hint letters (100% solid, 0% none), one value and one default for window and widget hints. | WK42, WK26, S23 |
| 2026-10-07 | "no, it should go from 0 to 100%, this is simple." This corrects an accidental choice to add a contrast floor for widget hint letters, which is void. Hint background opacity is user adjustable across the full 0-100% range, one value for window and widget hints, default 21%. No contrast floor, halo, minimum or automatic adjustment; low values show whatever lies beneath. | WK42, S23 |
| 2026-10-07 | "Record option 2: both separate settings go 0–100%". The Window mode hint color overlay (`window_mode_tint`) widens from 0–30% to 0–100%, default still 7%; it stays a separate setting from hint background opacity, which is unchanged. | WK38, S14 |
| 2026-10-07 | "can the tints in hint mode of the windows all be drawn on a layer above all windows, so where they intersect the colors mix, and then turn off the extra window border strokes". Each drawn window and widget card, including fullscreen windows, gets one tint over its whole extent in a layer above all windows and cards; overlapping tints use the settled option A, ordinary rear-first translucent layering, at the `window_mode_tint` strength (0–100%, default 7%). Window mode draws no window/card outline, border or fullscreen rim. Hint circles, letters, backgrounds, rims, press flashes, goo dye and fallback halo dye remain unchanged; Scottland Settings and its other overlays stay above the tint, untinted. (Supersedes the 10-04 WK37 outline row.) | WK14, WK37, S14 |
| 2026-10-13 | the user's saved Settings values (`hint_background_opacity = 80`, `window_mode_tint = 17.5`) set their fresh-install and Settings Defaults values, superseding the 2026-10-07 defaults of 21% and 7%; both controls retain their 0–100% ranges and separate behavior. | WK42, WK38, S23, S14 |
| 2026-10-15 | Active Window-mode filter exclusion makes nonmatching windows and widgets fully transparent even when a per-window opacity override is retained; clearing or exiting the filter restores the override. The above-window tint layer follows the same exclusion. | A20 |

## Pointer and touchpad gestures

| Date | Ruling | Where |
|---|---|---|
| 2026-11-04 | “I meant what I said on 10-06, and meant mouse middle button drag: that should move the window not resize it.” Three-finger touchpad click-drag resizes around the center; three-finger drag without a click moves; an ordinary mouse middle-button drag moves; a quick middle click reaches the app; pen and tablet behavior is unchanged. This corrects the 10-06 R7 interpretation that replaced touchpad resize. | L23, L24; touchpad_gestures |

## Window mode keys

| Date | Ruling | Where |
|---|---|---|
| 10-03 | Holding a window's hint solos it (keyboard solo), committed, no undo. | WK35 |
| 10-04 | Hold on the focused window's hint solos; hold on an unfocused window's hint pairs it. | WK35, WK36 |
| 10-04 | A three-finger hold on an unfocused window pairs it with the focused window (touchpad equivalent of the hint hold). | WK36 |
| 10-04 | A three-finger hold on the focused window solos it (built with solo). | WK35 |
| 10-04 | General rule: every gesture that drags a window (Super + drag, Super + double-tap drag lock, three-finger drag) has a hold form: the same gesture held still instead of dragged solos the focused window or pairs an unfocused one. | WK35, WK36 |
| 10-04 | Holding the halo counts as a hold form too. While any hold is in progress, a timing circle fills around the hint (or at the pointer), as Vimarchy does, completing when the hold fires. | WK35, WK36, WK39 |
| 10-05 | A pointer or touchpad hold that has fired is an offer while the fingers or button stay down, like the drag audition: dragging out of the hotspot cancels it (everything returns, the drag carries on); releasing inside commits. | WK35, WK36 |
| 10-04 | The focused window's hint acts on key release, so a hold can solo without first moving it. | WK35 |
| 10-04 | Double-tap must work at human timing (measured from release to next press). | WK15 |
| 10-07 | "maybe doubletap is a reasonable delay between mouse up's. if there's a hold on the second tap, it should automatically expire the double-tap". A double-tap is two releases within the double-tap delay (replacing the 10-04 measure from release to next press); if the second press becomes a hold, the double-tap expires and the hold solos or pairs. A hint hold that does nothing says why in Scottland's log. (Reported issue: "i think i know what it is i think i am double-tap-holding (tap to select, tap and hold to solo) is being read as a double-tap and converting it to a widget".) | WK15, WK39 |
| 10-07 | "after cycling through widget/periphery/center, it also cycles through the widget/periphery on the OTHER side, when cycling using the hints". Core PO, same day: five steps, today's three then the other side's periphery and widget, then repeat with the same start zone and side; every slow press moves the window. Core PO, same day: a window WG1 bars from becoming a widget, such as a dialog, skips both widget steps, which removes today's press that leaves a dialog in place; a quick repeat that cannot send such a window to a rail changes nothing, not even where the cycle is. Core PO, same day: a widget-start window double-tapped back to its starting rail resumes at center, as today, not at the other periphery. | WK7–WK9, WK15 |
| 11-21 | Use the existing home-row-first order and single-letter hints while the current represented set fits its capacity; use a wider common prefix only for overflow. Keep labels stable for survivors during one Window Mode invocation, but rank the current set from its underlying slot order on each new invocation so a surviving high-slot window returns to a single-letter label when the set fits. Preserve usable selection. | WK5 |
| 2026-12-03 | "window mode space and \ for filtering and gathering windows". In Window mode, Space opens the filter and Backslash gathers windows on standalone Scottland and the Omarchy adapter. Implemented in [#301](https://github.com/clickety-clacks/scottland/pull/301). | WK43 |

## Pairing (WK36)

| Date | Ruling |
|---|---|
| 10-04 | Side by side; sizes preserved, never resized, never scaled up; shrink together only if they don't fit, edge-to-edge only if needed; roughly equal magnification. |
| 10-04 | Other center windows stay and peek via window avoidance; nothing goes to the periphery. |
| 10-04 | Keep current left/right order; vertically centered; pair centered; halo gap given up first. |
| 10-04 | Nothing is locked afterwards. Pairing is an explicit request, so shrinking center windows is a granted exception to tenet 4. |
| 2026-10-06 | "going into pairing mode does NOT overwrite a window's saved position in the periphery." |
| 2026-10-06 | "can we make it so when paired neither of the paired windows is translucent, like a one-time override. dragging the window or otherwise repositioning it/manipulating it doesn't continue this lock. don't know if we need to set a separate flag on it, just set it to opaque once and any other subsequent manipulation does its natural thing." |

Specified in windowing-keys.md WK36 and WP1.

## Spread and solo (docs/spread.md)

| Date | Ruling |
|---|---|
| 10-03 | Spread is conservative: windows that don't have to move don't. |
| 10-03 | Solo: the soloed window takes the center; other center windows go to the periphery, which spreads; periphery windows move outward only if necessary. |
| 10-03 | Drag audition: pause 3 s in the center to see the solo; drop accepts, keep dragging refuses and everything returns exactly. |
| 10-03 | Arrivals may push periphery windows outward to stay larger, only when needed; no side crossing; vertical first; no undo; halo gap given up first; solo only on explicit request. |
| 10-03 | Audition hotspot up to 50 pt so refusing is clearly intentional. |

## Rails and widgets

| Date | Ruling | Where |
|---|---|---|
| 10-03 | Rail make-room: only widgets in the way move, ripple only when needed, no retiling, visual during drag, real on drop, exact restore on cancel. | WG26 |
| 10-04 | Rail make-room waits for a pause (hold buffer), animates every move, and applies to every way into a rail. | WG26 |
| 10-04 | The rail is a spread: the whole rail may re-lay out when needed. "Don't touch what doesn't need touching" is a preference (least total movement), not a prohibition; overlap only when the rail is truly full. | WG26 |
| 10-04 | Return on a focused widget always opens its window; nothing inside the widget gets it. | WG25 |
| 10-04 | Super+M taps cycle expanded -> collapsed -> hidden; holding is momentary (hide from expanded, expand otherwise). | WG16 |
| 10-04 | Entering Window mode temporarily expands collapsed and hidden widgets until Alt is released; hidden widgets still show attention. | WG16 |
| 10-04 | Attention while widgets are hidden: the widget slides in for the usual attention peek, then leaves a 24 pt strip at the screen edge breathing the attention color until the user goes to it; hovering the strip brings it in. | WG16 |
| 10-04 | The Super+M hold delay is 300 ms (same as the Alt hold), adjustable in Settings. | WG16 |

## Zones and scale

| Date | Ruling | Where |
|---|---|---|
| 10-04 | Returning to a zone restores both the remembered position and the Shift-pinned scale, through every return path (cycling by hint taps, Esc, double-tap and back). | WP1, WP5 |
| 10-04 | The pointer follows the desktop text size. | A17 |
| 10-04 | A window sent to the periphery without a remembered spot goes as close to the center as possible while overlapping the center (zone and its windows) as little as possible: it may hang a little into the center zone where that covers no center window; never just its middle point over the line with half of it still in the center; best effort when space is tight. Whether a few-point full-size sliver past the edge counts as center is secondary. | WP4, WP8 |

## Goo and appearance

| Date | Ruling | Where |
|---|---|---|
| 10-03 | Unfocused edge: adjustable gray tone and strength. | A16 |
| 10-03 | Attention color choice: theme, warm (red/amber) or cool (yellow/green). | GO22 |
| 10-03 | Dye strength setting for state colors. | GO23 |
| 10-03 | Watercolor wallpaper: local pickup and spread, in all of the goo (stronger where thick), persistent after motion settles. | GO24 |
| 10-04 | Pre-computed breath frames: a ceiling (about 50) and widen spacing above it; never fall off a cliff to the expensive path silently. | GO26 |

## Settings

| Date | Ruling | Where |
|---|---|---|
| 10-07 | The managed settings files are the source of truth: direct file edits update the running desktop and Settings, and Settings changes write back to the files. This is the settled file-wins policy and remains a 0.4 feature target, not a claim of availability on 0.3. The 0.4 Settings specification marks file-wins implemented but not yet tested. | 0.4 Settings S4 |

## Omarchy adapter, distro and flavorings

| Date | Ruling | Where |
|---|---|---|
| 10-03 | Overrides of Omarchy are reported with reasons, grouped by reason, explained by the user's default coding agent in plain words, leading with the user's own custom shortcuts. | O20 |
| 10-13 | Omarchy's Logout in Scottland must close apps and end Scottland's own session so a user can log in again, as Logout does in Omarchy; `uwsm stop` alone leaves Scottland running with an empty screen. | S9; docs/adapter-gaps.md AG39 |
| 10-03 | Gooarchy flavorings (curated widgets and defaults) install with the distro and with the Omarchy adapter; they may override Omarchy only where that's better for Gooarchy, always reported. | O21, P9 |
| 10-03 | The distro is Gooarchy, pronounced "goo-ah-shee". | distro-notes |
| 10-03 | Chromium ships with the system title bar and borders. | distro-notes |
| 10-04 | Strata is Gooarchy's standard file browser and replaces Files. | distro-notes |
| 10-04 | Gooarchy patterns after Omarchy but starts clean: nothing is borrowed to fill a gap (no bar yet means no bar), so the distro's deficit is clearly defined once it is built. | distro-notes |
| 10-04 | Gooarchy will have its own custom bar and its own notification system; until they exist it ships neither. | distro-notes |
| 10-05 | Fix the adapter's stock-path bugs from the gap audit: F9 push-to-talk, the stock screensaver's launch, the color picker shortcut, binding flags (repeating, locked, modified release chords), startup handlers (`hyprland.start`, `o.launch_on_start`); and requests the shim or Lua host cannot carry out must fail visibly to their callers instead of answering ok. Nothing beyond these. | O7, O22, O2, O23, O24; docs/adapter-gaps.md AG09/AG19/AG15/AG10/AG20 |
| 10-05 | Fix trust and privacy: screen sharing through a compatible portal backend selected for the Scottland desktop; password-manager capture exclusion enforced if Wayfire/wlroots can, and if it can't, the user must not be told it is (report what is possible, don't invent policy); real lock state; display off/on after lock or idle applied and reported; lid close/open. Where a fix needs a product choice the audit doesn't settle, pick nothing and ask. | E12, O27, O11, O25, O26; docs/adapter-gaps.md AG02/AG01/AG17/AG18/AG04 |
| 10-05 | The adapter brings over Omarchy's touchpad scroll speeds: the global touchpad scroll_factor and the per-app scroll_touchpad rules from the user's effective config, updating live; core gets a generic per-app touchpad scroll speed (config-driven app-id matching, no named apps) and alone keeps its current default. Nothing else from the audit's third group. | L17, O28; docs/adapter-gaps.md AG22/AG07 |
| 10-06 | Screen sharing for Omarchy-adapter users: the adapter's setup builds and installs Gooarchy's patched xdg-desktop-portal-wlr package, replacing Arch's, and reports the replacement. Note for later: once Gooarchy has a package repository, this must migrate to installing from it. | O29; docs/adapter-gaps.md AG02; Gooarchy docs/xdg-desktop-portal-wlr.md |
| 10-06 | Don't send the xdg-desktop-portal-wlr fixes upstream: we maintain our own public fork (clickety-clacks/xdg-desktop-portal-wlr), the fixes as commits on a branch from the 0.8.4 tag, tagged releases. At the very top of its README, and in CONTRIBUTING.md: AI-written submissions are welcome, but too many AI-written submissions that fail our adversarial review may result in a ban on having submissions accepted. Gooarchy's package builds from the fork's release. Supersedes "get the fixes accepted upstream" and "only until upstream releases them" in the 10-05 screen-sharing ruling. | AG02; Gooarchy docs/xdg-desktop-portal-wlr.md |
| 10-06 | Agent skills: the core `scottland` skill covers Scottland itself and stands alone. product owner: "this should definitely cover scottland specific things. also it should probably not recommend omarchy-related things"; "in the distro scottland stands alone". | E6 |
| 10-09 | Translate Omarchy’s existing screensaver window rule so only org.omarchy.screensaver opens fullscreen in Scottland; preserve ordinary windows, keep Omarchy unmodified, and document untranslated focus/cursor rules. Physical-screen acceptance follows merge. | the user’s make-full-screen choice, AG19, adapter L2 |
| 10-13 | Confirm AG19 question 4 after observing the Omarchy screensaver open windowed in Scottland 0.3: the mapped `org.omarchy.screensaver` must open fullscreen, while ordinary windows remain windowed. Keep Omarchy unmodified; leave focus and cursor rules untranslated. | the user’s direct ruling, AG19 question 4, `tests/omarchy-shim-test.py`, adapter L2 |
| 12-19 | Check every Omarchy release and release candidate: scan it for login, session and compositor changes, and test a clean install and an upgrade with a reboot in a VM. | O41 |
| 12-19 | An Omarchy version Scottland has not been tested with stops the update, with the choice to remove Scottland and continue. Scottland supports the current and previous Omarchy series. | O37, O38 |
| 12-19 | Warn once when an untested Omarchy version is offered, before the update rather than at the refusal, and say when Scottland is ready for it. A refusal says why and what to do. | O39, O40 |

## System tools (core/tools)

| Date | Ruling | Where |
|---|---|---|
| 10-06 | Scottland's system tools are Rust: "group the scripts by subsystem and make a single binary for that subsystem", in one Cargo workspace with a shared library crate and a thin `scottland` front command for discovery. Like the rest of core they run on any distro and never know about Omarchy. | core/tools/README.md |
| 10-06 | Remove keep mode: "wrt to keep mode i vote we just remove it. switching between the two just closes all the windows, keeps it clean". Switching between Scottland and Hyprland always closes the current desktop; no checkbox, no remembered choice, no service handover between running desktops. Adapter-gaps question 1 and the 1Password keep-mode crash are moot. | W2, W11 (W7–W9 removed); docs/adapter-gaps.md AG20/AG36 |
| 10-06 | "please keep a warning in the switcher that it WILL close all windows": the switch dialog warns, in place of the checkbox, that switching will close all windows in the current desktop. | W2 |
| 2026-10-27 | During package adoption, a missing or non-executable source-declared tool is named in a warning and only that tool is disabled; adoption continues with the available tools. The `scottland-source` identity check stays unchanged. | SA1; core/tools package adoption |

## Picker and clipboard empty-history presentation

| Date | Ruling | Where |
|---|---|---|
| 10-14 | After `scottland-clipboard clear` acknowledges clearing session history, it opens the existing generic picker with `--show-empty` and prompt `Clipboard history`. Zero rows show a nonselectable `No entries` view; ordinary empty picker input still cancels; nonempty picker behavior is unchanged. Normal dismissal means clear succeeded. Clear failure does not open the view; if presentation fails after clear, report that history is cleared and the view failed, without restoring it. No sentinel, second picker, or new dependency. | docs/clipboard.md CH11; docs/list-picker.md LP6 |

## Clipboard paste fallback

| Date | Ruling | Where |
|---|---|---|
| 11-15 | If the temporary primary-selection paste cannot be used, send Ctrl+V for GTK and other non-terminal apps; keep the existing Ctrl+Shift+V fallback for terminals. This change does not alter terminal or primary-selection behavior. | docs/clipboard.md CH15; `scottland-clipboardd` |

## Session environment

| Date | Ruling | Where |
|---|---|---|
| 10-08 | Boot, relog and reload use the live session values in the shared manager. Import each configured, set variable once. Log import or portal failures without retrying; login still starts the session watcher and ordinary hooks, and reload continues its plugin/config work. At login, restart only active or transitioning portal units that predate the successful import; do not restart failed portal units. On reload, import the live values without restarting already-running services. | E1, `core/autostart.d/05-import-environment` |

## Window notes

| Date | Ruling | Where |
|---|---|---|
| 10-09 | A widget shows one plugin-drawn note dot at its lower corner away from the screen edge; it shows no note text and the dot does not react to hover. The widget card, state file and D-Bus properties do not change. | NT-16 |
| 10-09 | Notes are quiet labels. Adding, updating, removing or showing one does not request attention, change focus, raise a window or notify the user. | NT-7 |

## Knocks (concept in discussion; docs/knocks.md)

| Date | Ruling |
|---|---|
| 10-04 | Attention generalizes beyond agents: objects exist whether or not they're on the desktop; windows/widgets are representations of the ones that are forefront; an object asks for the user with a knock (ephemeral, not a window or widget, with a message and optionally an answer UI). |
| 10-04 | A knock's look is organic to what it is (the attention goo, a vignette), not just another window. |
| 10-04 | From a knock the user can answer directly with its UI, or invite the object in (find or open its window, bring it center, and tell the object to focus on that knock). |
| 10-04 | Mapping a knock to its sender's window must be dependable. |
| 10-04 | The bigger frame is attention regimes: center, periphery, widgets, and the ether (objects not on the desktop that still exist and can be promoted). Scottland models and visualizes all of it. | P15 |
| 10-04 | The ether is a mental place, not a spot on screen: closed things still exist and can keep running. Knocks must be reachable and actionable in every form a sender takes on the desktop: window, scaled window, widget. | docs/knocks.md |
| 10-04 | The breathing border is the direct representation of a knock; the hover swell of a border is the interaction to reach it. | docs/knocks.md |
| 10-04 | Knocks from objects on the desktop matter most (the user elected them to be there). Knock priority comes from another system; Scottland only renders it. | docs/knocks.md |
| 10-04 | Knocks have many channels, not one: every window is a channel for its object's knocks, and knocks from objects not on the desktop coexist with them; nothing is ranked against anything else. | docs/knocks.md |

## Middle-press window drag

| Date | Ruling | Where |
|---|---|---|
| 10-06 | Ruled: “any real middle press drags the window; a stock pen does nothing until you remap a button with another tool.” For L24 this means ordinary mouse middle-button drag; it does not replace the touchpad's three-finger click-drag resize. `BTN_STYLUS` stays client input; Scottland adds no pen remapping or setting. A quick middle click still reaches the app; R5 waits on WK39 hold forms. | L24; R1–R8 |
| 11-04 | the user corrected the 10-06 interpretation: a three-finger click-drag on a touchpad resizes around the window center; a three-finger drag without a click still moves; ordinary mouse middle-button drag moves; quick middle click reaches the app; pen/tablet behavior is unchanged. The R7 clause that replaced touchpad resize is withdrawn. | L23–L24 |

## Testing

| Date | Ruling | Where |
|---|---|---|
| 10-04 | Testing standard: real input and an independently observable result; wait on state, not sleeps; check the screen for rendering claims; no wall-clock budgets in functional gates (benchmarks separate); count checks honestly; own your session and clean up exactly what you create; no source-text assertions; no retrying the action under test. Ineffective tests are deleted, not kept as gates; what still needs a real test is listed. | AGENTS.md "Testing standard"; docs/tests-todo.md |
| 10-05 | Esc returns the object you are holding to where its move began. A re-grab of the same object continues that move whatever form it now has (a window that became a widget, or a widget that became a window); grabbing a different object starts a new move. (Replaces an earlier 10-05 entry that wrongly limited chaining to the same form.) | L27, L23, WG14 |
| 10-05 | Super+arrows navigate between windows: focus moves to the neighboring window in that direction. They replace Wayfire's stock grid snapping on those keys. | WK40 |
| 10-05 | Watercolor goo is one dye, not segregated kinds. Focus and attention color dye all of a window's goo, not a band at its wall. Dye density, swirl and spread are settings. The goo picks up the color of whatever is under it (wallpaper or window content) and mixes it into the dye already there, like mixing watercolors; picked-up color spreads and swirls like any dye, smearing the material beneath. Supersedes the wall-band and wallpaper-only parts of GO15/GO24. | GO28 |
| 10-05 | Dye release is the rate at which dye enters the goo. The setting called dye strength is dye density, and is named that. | GO23, GO28 |
| 10-05 | Remove the drag audition (pausing during a drag to solo) altogether, with its timeout setting in Settings: the three-finger hold does the job. (Supersedes the two 10-05 re-arm entries.) | SP7 |
| 10-05 | Peeking is temporary and never moves a window's true location, so it never violates "stays put". Soloed, paired, audition-dropped and focused windows get no special anchoring in the peek engine: any window that is covered peeks like any other. **Resolved 10-07 (see below):** the focused window is the exception, not the rule. WK13's 10-02 anchoring stands; only the solo, pair and audition parts of this entry are in effect. | WK13, WK36, spread |
| 10-07 | Stay-still rule: "the active window NEVER moves  automatically without the user explicitely doing it." This settles the 10-05 entry above in WK13's favor: the focused window's 10-02 anchoring was never limited to avoidance, so it keeps that anchoring against peeking too, with no exception for solo, pair or audition. WK13 states the settled policy. The 0.4 focused-window source change and its unit results are complete; that evidence does not establish current 0.3 behavior. The current 0.3 source contains the focused anchor, but no current-target runtime acceptance is recorded. | WK13 |
| 10-05 | Entering Window mode, a hint appears only once it has settled: never drawn, removed, then drawn again while placement and window avoidance run. | WK41 |
| 10-05 | Window mode works with all windows across all screens. You can pair with a window on another screen: the window whose hint you are manipulating moves to the screen where its partner is. | WK, WK36 |
| 10-05 | A solo or pair from a hold is an audition. Starting to drag cancels it, as does Esc. During a pair audition the pointer may not be over where the held window is drawn; that's fine, since nothing really moved. When the cursor moves again, the held window returns to its position under the cursor and drags as normal. | WK35, WK36, WK39 |
| 10-05 | The hotspot setting stays (only the drag audition and its timeout are removed): moving beyond the hotspot is what counts as starting to drag, which cancels a hold's audition. The keyboard hint hold stays immediate, because it is intentional; a pointer hold is an audition because the user may just be thinking about where to move the window. | WK35, WK36, WK39 |
| 10-05 | **Withdrawn 10-05 (complexity remains unresolved).** Multiple screens: every screen always shows all the widgets, in both rails. Windowizing a widget (any method) removes it from the rails on all screens; on the screens where it wasn't windowized it animates out of the sides. Widgetizing a window makes it animate in from the sides on the other screens. If widgets are in collapsed or hidden mode there, they peek in at expanded size as they do for attention, without attention rendering unless they are calling for attention. | WG, L1, L3 |
| 10-05 | Window mode works across all screens simultaneously. You can pair with a window on another screen: holding on an unfocused window on another screen moves the focused window to that screen to audition the pair. Esc and dragging out of the hotspot cancel the audition. | WK, WK36, WK39 |
| 10-05 | Getting between screens. Dragging across a side-by-side edge is the ordinary drag: the window morphs into its widget as it enters the rail (WG13) and you are still dragging it as it continues onto the next screen; dragged out of the rails there, it is a window on that screen. Screens above and below each other: ordinary window dragging. Keyboard: in Window mode, Shift+tapping a hint cycles that window through the center zones of all the screens. | WG1, WG13, WK |
| 10-05 | Scottland does not promise to hide windows from screen sharing. Omarchy's no_screen_share rules are not enforced, and the user is told so in the override report; none of the capture-exclusion options is built. | O27, AG01 |
| 10-05 | Screen sharing: fix the generic wlroots backend (xdg-desktop-portal-wlr) rather than write our own or fork Hyprland's. Diagnose the remaining stall, get the fixes accepted upstream, and ship a patched copy only until upstream releases them. The picker is chosen separately (xdpw calls an external picker). Our own backend, likely a fork of xdpw, is for later and only if window sharing is wanted, which first needs Wayfire to capture single windows. (The upstream part is superseded 10-06: our own fork, nothing sent upstream.) | AG02 |
| 10-05 | Gooarchy kernel: build our own from Omarchy's linux-omarchy patch set plus our own fixes (first the Cirrus spk-id fix), default once it passes the VM test and real hardware; no dependency on Omarchy's package repository. | distro-notes |
| 10-05 | Hitting the pointer against the left or right edge of the screen reveals hidden or collapsed widgets. They don't hide or collapse again until the pointer moves out of the rail. | WG16, WG19 |
| 10-05 | Goo: the balance between focus/attention color and picked-up color is a slider. The "Wallpaper soak" setting is labeled "Wallpaper pickup". | GO28 |
| 10-05 | Dye density scales all dye in the goo, picked-up color included, not only focus and attention color. | GO23, GO28 |
| 10-05 | Super+arrows reach widgets too: rail widgets are navigation targets like any window, judged by where they appear. No skip rules beyond what moving to the neighbor in that direction needs (not minimized-but-visible things, not widgets, not the periphery). | WK40 |

| 10-14 | Switching dark/light mode restores the wallpaper last used in that mode alongside its remembered theme. Preserve manual choices and theme-only state; unavailable images fall back without blanking or retry loops. No new daemon, UI, config or timer migration. Device validation follows reviewed source landing. | O18, omarchy-theme-memory |

### 2027-01-01 — Customer references at publication

The existing publisher checks the release body and every attached signed package before it makes the draft public. A reference finds its target in the package set or in public material a customer can reach anonymously. The per-archive receipt uses the archive SHA-256 so downstream publishers can identify the same bytes. See [RP1](../core/INVARIANTS.md#release-publication).

Check A resolves a helper's own usage line against a sibling executable with the same name in the archive. For a bare command, the public entry point takes precedence over a private helper with the same name. Check A follows that entry point to the packaged executable and checks native subcommands against its embedded command tables.

Check A flags known internal machine names in customer text. It compares runs of ASCII letters with the shared digest inventory after lowercasing, so digits and underscores separate tokens.
