# Touchpad disable and restore

Use a disposable Linux VM with Scottland Core installed from the revision being
tested. Give the guest an isolated seat with no other external pointing devices
and no host input passthrough. The unprivileged test user needs access to seatd,
evdev and guest uinput. Provide a guest-local virtual DRM output. Install Wayfire with its DRM and libinput backends,
GTK 4, python-gobject, python-evdev and the `libinput list-devices` tool. From the matching checkout run

```sh
dbus-run-session -- tests/touchpad-seat/run.py build
```

The journey starts Wayfire twice with the same private state directory. A named
guest touchpad supplies left clicks and a removable USB mouse supplies right
clicks. For each probe the test reads the press and release back from that
device's evdev node and checks what a fullscreen Wayland client received.
It checks mouse attachment and removal in conditional mode, unconditional off,
same-name pad reconnection, configuration reload and session restart. It checks
off with the mouse removed so conditional suppression cannot mask a lost
setting. libinput 1.31 and later suspend the pad only after the attached
mouse sends an event, so each attached mouse moves before the checks. It then turns the pad on and checks delivery from both devices.

The printed evidence directory contains the checkout revision, installed plugin
digest, installed libinput version, udev device classifications, the matching libinput device reports,
compositor and client logs and per-session observations in JSON Lines. The
runner checks that libinput recognizes each named pointer and exposes tapping
on the touchpad, including after reconnect.
A failed run keeps its evidence and exits with an error. Record the installed
package build revision alongside these files when reporting a run.
