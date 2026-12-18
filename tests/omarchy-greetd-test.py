#!/usr/bin/env python3
"""Check the runtime config projection and dispatcher in a disposable namespace."""
import os
import runpy
import shutil
import socket
import subprocess
import tempfile
import tomllib
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPLASH = Path(os.environ["OMARCHY_PATH"]) / "default/splash"
STOCK_PATH = "/usr/share/omarchy/default/splash"
GREETD = ROOT / "omarchy/greetd"
source = runpy.run_path(str(GREETD / "start-greetd"))

with tempfile.TemporaryDirectory(prefix="scottland-greetd-") as temp:
    root = Path(temp)
    for autologin in (False, True):
        config = f"""[general]
service = 'omarchy-login'
[default_session]
command  =  '{STOCK_PATH}/greeter tester$' # keep comment
user = 'greeter'
"""
        if autologin:
            config += f'[initial_session]\ncommand = "{STOCK_PATH}/login-session"\nuser = "tester$"\n'
        projected = source["render_config"](config, Path("/run/scottland-greetd"))
        values = tomllib.loads(projected)
        assert "# keep comment" in projected
        assert values["general"] == {"service": "omarchy-login"}
        assert values["default_session"] == {"command": "/run/scottland-greetd/greeter tester$", "user": "greeter"}
        if autologin:
            assert values["initial_session"] == {"command": "/run/scottland-greetd/session", "user": "tester$"}
        else:
            assert "initial_session" not in values

    stock = root / "splash"
    shutil.copytree(SPLASH, stock)
    target = Path("/run/greeter-test")
    session = Path("/run/scottland-greetd/session")
    before = source["render_greeter"](stock, target, session)
    assert '["/run/scottland-greetd/session"]' in before["ui/greeter.qml"]
    qml = stock / "ui/greeter.qml"
    old = qml.read_text()
    qml.write_text(old.replace(f'["{STOCK_PATH}/login-session"]',
                               f"[  '{STOCK_PATH}/login-session'  ]") + "// updated greeter\n")
    after = source["render_greeter"](stock, target, session)
    assert '["/run/scottland-greetd/session"]' in after["ui/greeter.qml"]
    assert "updated greeter" in after["ui/greeter.qml"]
    assert "updated greeter" not in before["ui/greeter.qml"]
    qml.write_text(old.replace(f'["{STOCK_PATH}/login-session"]', '["/unknown"]'))
    try:
        source["render_greeter"](stock, target, session)
    except ValueError:
        pass
    else:
        raise AssertionError("unrecognized QML launch target was projected")

    selection, sddm = root / "selection", root / "sddm.conf"
    for desktop, expected in (("scottland.desktop", "scottland-migrated"), ("omarchy.desktop", "hyprland")):
        sddm.write_text(f"[Autologin]\nSession={desktop}\n")
        selection.unlink(missing_ok=True)
        assert source["migrate_selection"](selection, sddm) == expected
        selection.write_text("hyprland\n")
        assert source["migrate_selection"](selection, sddm) == "hyprland"

    runtime = root / "runtime"
    (runtime / "greeter-status").mkdir(parents=True)
    qml.write_text(old)
    selection.write_text("scottland-test\n")
    captures = []

    def observe_greeter(command):
        captures.append((Path(command[1]).parent / "ui/greeter.qml").read_text())
        assert command[2:] == ["tester$"]
        return 0

    greeter = source["greeter"]
    with patch.dict(greeter.__globals__, STOCK_SPLASH=stock, RUNTIME=runtime, SELECTION=selection), \
         patch.dict(os.environ, XDG_RUNTIME_DIR=temp), patch.object(subprocess, "call", observe_greeter):
        assert greeter(["tester$"]) == 0
        qml.write_text(old + "// replaced while daemon stays up\n")
        assert greeter(["tester$"]) == 0
        assert "replaced while daemon stays up" not in captures[0]
        assert "replaced while daemon stays up" in captures[1]
        qml.write_text(old.replace(f'["{STOCK_PATH}/login-session"]', '["/unknown"]'))
        with patch.object(os, "execv") as native:
            greeter(["tester$"])
            native.assert_called_once_with(str(stock / "greeter"), [str(stock / "greeter"), "tester$"])
        assert (runtime / "greeter-status/failed").read_text() == "scottland-test\n"

    def command(name, body):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    command("stock/login-session", 'echo native-v1')
    command("libexec/scottland-omarchy-compat", 'exit "$COMPAT_STATUS"')
    command("bin/start-scottland", "echo scottland")
    command("bin/systemd-run", "echo notice")
    selection.write_text("scottland-test\n")

    entry = (GREETD / "session").read_text()
    for installed, fixture in (
        ("/usr/share/omarchy/default/splash/login-session", "/test/stock/login-session"),
        ("/usr/lib/scottland/libexec/scottland-omarchy-compat", "/test/libexec/scottland-omarchy-compat"),
        ("/usr/bin/start-scottland", "/test/bin/start-scottland"),
        ("/var/lib/scottland/greetd-selection", "/test/selection"),
    ):
        entry = entry.replace(installed, fixture)
    (root / "session").write_text(entry)

    command("bin/loginctl", 'if [[ "$1" == show-user ]]; then echo c1; else echo "$TEST_SERVICE"; fi')
    command("bin/gdbus", "exit 0")
    command("bin/omarchy-notification-send", 'echo "$*"')
    command("bin/omarchy-version", "echo 4.6.0-1")
    (root / "supported-series").write_text("4.5\n4.6\n")
    (root / "config-failed").write_text("scottland-projection\n")
    compat = (ROOT / "omarchy/libexec/scottland-omarchy-compat").read_text()
    compat = compat.replace("/var/lib/scottland/greetd-selection", "/test/selection")
    compat = compat.replace("/run/scottland-greetd/config-failed", "/test/config-failed")
    (root / "notice").write_text(compat.replace('series_file=$script_dir/../supported-series',
                                                'series_file=/test/supported-series'))
    (root / "notice").chmod(0o755)

    subprocess.run([
        "bwrap", "--unshare-all", "--die-with-parent", "--clearenv",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib", "/lib64", "--symlink", "usr/bin", "/bin",
        "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
        "--bind", temp, "/test",
        "--setenv", "PATH", "/test/bin:/usr/bin", "--setenv", "HOME", "/tmp",
        "--setenv", "XDG_SESSION_ID", "c1", "/usr/bin/bash", "-euc", """
            export COMPAT_STATUS=0
            test "$(bash /test/session)" = scottland
            export COMPAT_STATUS=1
            test "$(bash /test/session)" = "$(printf 'notice\nnative-v1')"
            test "$(bash /test/session)" = native-v1
            printf '#!/bin/bash\necho native-v2\n' >/test/stock/new
            chmod +x /test/stock/new
            mv /test/stock/new /test/stock/login-session
            test "$(bash /test/session)" = native-v2
            printf 'scottland-next\n' >/test/selection
            export COMPAT_STATUS=0
            test "$(bash /test/session)" = scottland
            rm /test/libexec/scottland-omarchy-compat
            test "$(bash /test/session)" = native-v2
            printf 'scottland-projection\n' >/test/selection
            export TEST_SERVICE=login
            test -z "$(/test/notice --notify-projection-failure)"
            export TEST_SERVICE=omarchy-login
            result=$(/test/notice --notify-projection-failure 2>/dev/null)
            [[ "$result" == *"Scottland could not prepare the Omarchy login"* ]]
            test -z "$(/test/notice --notify-projection-failure)"
        """,
    ], check=True)

    switch = ROOT / "omarchy/bin/scottland-switch"
    helper = (ROOT / "omarchy/helper/scottland-session-helper").read_text()
    helper = helper.replace("/var/lib/scottland/greetd-selection", "/test/runtime/selected")
    helper = helper.replace("/run/user/$uid", "/test/runtime")
    (root / "helper").write_text(helper)
    command("bin/omarchy-hyprland-window-close-all", 'kill -HUP "$PPID"')
    command("bin/pkexec", 'echo "authorize $*"')
    command("bin/id", 'if [[ $1 == -nu ]]; then echo tester; else echo 1000; fi')
    command("bin/loginctl", '''
        case "$1:$4" in
          show-seat:ActiveSession) echo c1 ;;
          show-session:User) echo "${SESSION_UID:-1000}" ;;
          show-session:Type) echo wayland ;;
          show-session:Desktop) echo Hyprland ;;
          *) exit 1 ;;
        esac
    ''')
    command("bin/stat", 'echo 1000')
    command("bin/runuser", 'echo "as-user $*"; shift 3; exec "$@"')
    command("bin/hyprctl", '''
        [[ $XDG_RUNTIME_DIR == /test/runtime && $HYPRLAND_INSTANCE_SIGNATURE == test_instance ]] || exit 3
        case $1 in
          clients)
            echo "enumerate" >>/test/runtime/close-events
            default='[{"address":"0x10"}]'
            echo "${CLIENT_REPLY-$default}" ;;
          dispatch)
            [[ $2 == 'hl.dsp.window.close({ window = "address:0x10" })' ]] || exit 4
            echo "dispatch" >>/test/runtime/close-events
            if [[ ${CLOSE_STATUS:-0} == 1 ]]; then echo "transport error"; exit 1; fi
            echo "${CLOSE_REPLY:-ok}" ;;
          *) exit 2 ;;
        esac
    ''')
    command("bin/systemd-run", 'echo "queue $*"')
    command("bin/systemctl", '''
        if [[ $1 == is-active && $2 == --quiet && $3 == greetd.service ]]; then
            exit 0
        elif [[ $1 == is-active || $2 == is-active ]]; then
            exit 1
        fi
        echo "manager $*" >>/test/runtime/close-events
        echo "manager $*"
    ''')
    instance = runtime / "hypr/test_instance"
    instance.mkdir(parents=True)
    # The live instance's owner is the sandbox's init (PID 1). An ended Scottland session's
    # socket stays behind with a dead owner and must not count as a second Hyprland.
    (instance / "hyprland.lock").write_text("1\nwayland-1\n")
    stale = runtime / "hypr/scottland_1_999999"
    stale.mkdir()
    (stale / "hyprland.lock").write_text("999999\nwayland-1\n")
    with socket.socket(socket.AF_UNIX) as ipc, socket.socket(socket.AF_UNIX) as stale_ipc:
        ipc.bind(str(instance / ".socket.sock"))
        stale_ipc.bind(str(stale / ".socket.sock"))
        subprocess.run([
            "bwrap", "--unshare-all", "--uid", "0", "--die-with-parent", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
            "--symlink", "usr/lib", "/lib64", "--symlink", "usr/bin", "/bin",
            "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--bind", temp, "/test", "--ro-bind", str(switch), "/switch",
            "--setenv", "PATH", "/test/bin:/usr/bin", "--setenv", "HOME", "/tmp",
            "--setenv", "XDG_SESSION_ID", "c1", "--setenv", "HYPRLAND_INSTANCE_SIGNATURE", "test_instance",
            "--setenv", "SCOTTLAND_HOOKS", "/test/no-hooks", "/usr/bin/bash", "-euc", """
                forward=$(XDG_CURRENT_DESKTOP=Hyprland /switch --to scottland)
                [[ "$forward" == 'authorize /usr/lib/scottland/scottland-session-helper switch scottland close c1 test_instance' ]]
                unset XDG_SESSION_ID
                forward=$(XDG_CURRENT_DESKTOP=Hyprland /switch --to scottland)
                [[ "$forward" == 'authorize /usr/lib/scottland/scottland-session-helper switch scottland close  test_instance' ]]
                export XDG_SESSION_ID=c1
                reverse=$(XDG_CURRENT_DESKTOP=Scottland /switch --to hyprland)
                [[ "$reverse" == 'authorize /usr/lib/scottland/scottland-session-helper switch hyprland close c1' ]]
                echo hyprland >/test/runtime/selected
                queued=$(PKEXEC_UID=1000 bash /test/helper switch scottland close c1 test_instance)
                [[ "$queued" == *' relogin tester greetd c1 test_instance' ]]
                missing_id=$(PKEXEC_UID=1000 bash /test/helper switch scottland close '' test_instance)
                [[ "$missing_id" == *' relogin tester greetd c1 test_instance' ]]
                [[ $(cat /test/runtime/selected) == hyprland ]]
                if output=$(SESSION_UID=1001 PKEXEC_UID=1000 bash /test/helper switch scottland close '' test_instance 2>&1); then
                    exit 1
                fi
                [[ "$output" == 'Scottland: cannot identify the outgoing Hyprland session' ]]
                [[ $(cat /test/runtime/selected) == hyprland ]]
                for failure in CLOSE_STATUS=1 'CLOSE_REPLY=dispatcher-error'; do
                    : >/test/runtime/close-events
                    if output=$(env "$failure" bash /test/helper relogin tester greetd c1 test_instance 2>&1); then
                        exit 1
                    fi
                    [[ "$output" == *'Hyprland rejected a window close'* ]]
                    [[ $(cat /test/runtime/close-events) == $'enumerate\ndispatch' ]]
                    [[ $(cat /test/runtime/selected) == hyprland ]]
                done
                for invalid in '' '{}' '[] []' '[' '[{}]' '[null]' '[{"address":""}]'; do
                    : >/test/runtime/close-events
                    if output=$(CLIENT_REPLY="$invalid" bash /test/helper relogin tester greetd c1 test_instance 2>&1); then
                        exit 1
                    fi
                    [[ "$output" == *'could not enumerate Hyprland windows'* ]]
                    [[ $(cat /test/runtime/close-events) == enumerate ]]
                    [[ $(cat /test/runtime/selected) == hyprland ]]
                done
                : >/test/runtime/close-events
                CLIENT_REPLY='[]' bash /test/helper relogin tester greetd c1 test_instance >/dev/null
                [[ $(cat /test/runtime/close-events) == $'enumerate\nmanager '* ]]
                [[ $(cat /test/runtime/selected) == scottland-* ]]
                reverse_queue=$(PKEXEC_UID=1000 bash /test/helper switch hyprland close c1 test_instance)
                [[ "$reverse_queue" == *' relogin tester greetd' ]]
                : >/test/runtime/close-events
                relogin=$(bash /test/helper relogin tester greetd c1 test_instance)
                [[ "$relogin" == 'as-user -u tester -- env XDG_RUNTIME_DIR=/test/runtime HYPRLAND_INSTANCE_SIGNATURE=test_instance /usr/bin/bash -s'* ]]
                [[ "$relogin" == *$'manager stop greetd\n'*'manager start greetd' ]]
                [[ $(cat /test/runtime/close-events) == $'enumerate\ndispatch\nmanager '* ]]
                [[ $(cat /test/runtime/selected) == scottland-* ]]
                if output=$(bash /test/helper relogin tester greetd c1 '../bad' 2>&1); then
                    exit 1
                fi
                [[ "$output" == 'Scottland: cannot identify the outgoing Hyprland session' ]]
            """,
        ], check=True)

print("greetd projection, migration, notices, stock replacement, removal and authorized window-close ordering passed")
