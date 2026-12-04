#!/usr/bin/env python3
"""Check the runtime config projection and dispatcher in a disposable namespace."""
import os
import runpy
import shutil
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

print("greetd live greeter refresh, both authentication projections, SDDM migration, authenticated one-shot notices, stock replacement and package removal passed")
