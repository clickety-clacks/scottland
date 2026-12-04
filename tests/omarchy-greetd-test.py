#!/usr/bin/env python3
"""Check the runtime config projection and dispatcher in a disposable namespace."""
import os
import runpy
import subprocess
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPLASH = Path(os.environ["OMARCHY_PATH"]) / "default/splash"
STOCK_PATH = "/usr/share/omarchy/default/splash"
GREETD = ROOT / "omarchy/greetd"
source = runpy.run_path(str(GREETD / "start-greetd"))

with tempfile.TemporaryDirectory(prefix="scottland-greetd-") as temp:
    root = Path(temp)
    for autologin in (False, True):
        config = f'[general]\nservice = "omarchy-login"\n[default_session]\ncommand = "{STOCK_PATH}/greeter tester"\nuser = "greeter"\n'
        if autologin:
            config += f'[initial_session]\ncommand = "{STOCK_PATH}/login-session"\nuser = "tester"\n'
        rendered = source["render"](config, SPLASH, Path("/run/scottland-greetd"))
        values = tomllib.loads(rendered["config.toml"])
        assert values["general"] == {"service": "omarchy-login"}
        assert values["default_session"] == {"command": "/run/scottland-greetd/greeter tester", "user": "greeter"}
        if autologin:
            assert values["initial_session"] == {"command": "/run/scottland-greetd/session", "user": "tester"}
        else:
            assert "initial_session" not in values
        assert '["/run/scottland-greetd/session"]' in rendered["ui/greeter.qml"]

    selection, sddm = root / "selection", root / "sddm.conf"
    for desktop, expected in (("scottland.desktop", "scottland-migrated"), ("omarchy.desktop", "hyprland")):
        sddm.write_text(f"[Autologin]\nSession={desktop}\n")
        selection.unlink(missing_ok=True)
        assert source["migrate_selection"](selection, sddm) == expected
        selection.write_text("hyprland\n")
        assert source["migrate_selection"](selection, sddm) == "hyprland"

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
        """,
    ], check=True)

print("greetd password and autologin projection, both SDDM choices, one fallback notice, stock replacement and package removal passed")
