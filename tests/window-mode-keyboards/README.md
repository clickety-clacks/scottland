# Window Mode across keyboards

Run inside a disposable Arch VM with no host input passthrough. Install the Scottland Core
and configuration being tested, plus Wayfire, GTK 4, python-gobject, python-evdev, seatd, a C
compiler, pkgconf, Wayland, libxkbcommon and wlroots 0.20 development headers. Start seatd
with the guest input group and give the unprivileged test user access to the seatd socket and
/dev/uinput. Run from the checkout in a D-Bus session.

```sh
dbus-run-session -- tests/window-mode-keyboards/run.sh build
```

The 24 scenarios use two guest uinput keyboards. The first supplies Alt and the second holds
the hint. Pair and Solo run with Alt held and tapped, the second keyboard using either US or
German Neo, and a virtual keyboard absent or interleaving a modifier notification using US or
Neo. The fixture reads the actual event source and symbol, confirms the hold ring, checks
compositor window frames while the hint is held, and checks that they persist after release.
Each scenario opens fresh windows. Logs and generated helpers stay under the output directory.
An additional US scenario uses physical Space to open a filter and matches a window by title,
then uses physical Backslash to gather an eligible periphery window. Both events come from
the second keyboard after an Alt tap on the first.
