#!/bin/bash
# Run as an unprivileged input-group user inside a disposable Linux VM with seatd.
set -euo pipefail
systemd-detect-virt --vm --quiet || { echo 'This test requires a disposable VM.' >&2; exit 1; }
[[ $EUID != 0 && -w /dev/uinput ]] || { echo 'Run as an unprivileged VM user with /dev/uinput access.' >&2; exit 1; }
test_dir=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$test_dir/../.." && pwd)
mkdir -p "${1:?pass a directory for test logs}"
work=$(mktemp -d "$(realpath "$1")/window-mode-keyboards.XXXXXX")
echo "Test logs: $work"
cleanup() {
    for pid in "${wayfire_pid:-}" "${input_pid:-}"; do
        if [[ -n $pid ]]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    done
}
trap cleanup EXIT
export GUEST_INPUT_SOCKET="$work/input.sock"
export SCOTTLAND_VIRTUAL_KEYBOARD="$work/virtual-keyboard"
export WLR_BACKENDS=headless,libinput WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman LIBSEAT_BACKEND=seatd
protocol="$repo/core/plugin/protocols/virtual-keyboard-unstable-v1.xml"
wayland-scanner client-header "$protocol" "$work/virtual-keyboard-client.h"
wayland-scanner private-code "$protocol" "$work/virtual-keyboard-protocol.c"
cc -O2 -I"$work" "$test_dir/virtual-keyboard.c" "$work/virtual-keyboard-protocol.c" \
    -o "$SCOTTLAND_VIRTUAL_KEYBOARD" $(pkgconf --cflags --libs wayland-client xkbcommon)
cc -O2 -shared -fPIC "$test_dir/seat-trace.c" -o "$work/seat-trace.so" \
    $(pkgconf --cflags wlroots-0.20) $(pkgconf --libs xkbcommon) -ldl
sha256sum /usr/lib/wayfire/libscottland.so
/usr/bin/python -u "$test_dir/input.py" "$GUEST_INPUT_SOCKET" >"$work/input.log" 2>&1 &
input_pid=$!
for _ in {1..100}; do
    [[ -S $GUEST_INPUT_SOCKET ]] && break
    kill -0 "$input_pid"
    sleep .1
done
[[ -S $GUEST_INPUT_SOCKET ]]
status=0
for layout in us neo; do
    trial="$work/$layout"
    mkdir -m700 -p "$trial"/{home,config,runtime,session,tmp}
    export HOME="$trial/home" XDG_RUNTIME_DIR="$trial/runtime" XDG_CONFIG_HOME="$trial/config"
    export SCOTTLAND_SESSION_DIR="$trial/session" TMPDIR="$trial/tmp"
    /usr/lib/scottland/libexec/scottland-build-config --output "$trial/stock.ini"
    sed 's/^scottland_hooks = .*/scottland_hooks = true/' "$trial/stock.ini" >"$trial/test.ini"
    printf '\n[input:Scottland guest keyboard 1]\nxkb_layout = us\nxkb_variant =\n' >>"$trial/test.ini"
    if [[ $layout == neo ]]; then map=de; variant=neo; else map=us; variant=; fi
    printf '\n[input:Scottland guest keyboard 2]\nxkb_layout = %s\nxkb_variant = %s\n' "$map" "$variant" >>"$trial/test.ini"
    LD_PRELOAD="$work/seat-trace.so" wayfire -c "$trial/test.ini" >"$trial/wayfire.log" 2>&1 &
    wayfire_pid=$!
    for _ in {1..100}; do
        export WAYFIRE_SOCKET=$(find "$XDG_RUNTIME_DIR" "$TMPDIR" -type s -name '*wayfire*' -print -quit)
        export WAYLAND_DISPLAY=$(find "$XDG_RUNTIME_DIR" -maxdepth 1 -type s -name 'wayland-*' -printf '%f\n' -quit)
        [[ -n $WAYFIRE_SOCKET && -n $WAYLAND_DISPLAY ]] && break
        kill -0 "$wayfire_pid"
        sleep .1
    done
    [[ -n $WAYFIRE_SOCKET && -n $WAYLAND_DISPLAY ]]
    /usr/bin/python -u "$test_dir/matrix.py" "$trial/wayfire.log" "$layout" | tee "$trial/results.log" || status=1
    kill "$wayfire_pid" 2>/dev/null || :
    wait "$wayfire_pid" 2>/dev/null || :
    wayfire_pid=
    grep -E '^LAB KEY|scottland: (solo|spread|pairing)' "$trial/wayfire.log" | tail -90
done
exit "$status"
