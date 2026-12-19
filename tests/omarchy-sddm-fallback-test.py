#!/usr/bin/env python3
"""Exercise the SDDM handoff with isolated configuration and a simulated PAM seat."""
import os
import subprocess
import tempfile
from pathlib import Path

HELPER = Path(__file__).resolve().parents[1] / "omarchy/helper/scottland-session-helper"

with tempfile.TemporaryDirectory(prefix="scottland-sddm-fallback-") as scratch:
    base = Path(scratch)
    for name in ("bin", "etc/sddm.conf.d", "run", "local/share/wayland-sessions"):
        (base / name).mkdir(parents=True)

    config = base / "etc/sddm.conf.d"
    preferred = config / "zz-scottland.conf"
    preferred.write_text("[Autologin]\nSession=scottland.desktop\n")
    temporary = config / "zzzz-scottland-once.conf"
    omarchy_entry = base / "local/share/wayland-sessions/omarchy.desktop"
    omarchy_entry.touch()

    def command(name, script):
        path = base / "bin" / name
        path.write_text("#!/bin/sh\nset -eu\n" + script)
        path.chmod(0o755)

    command("id", "echo fixtureuser\n")
    command("systemd-run", 'printf "%s\\n" "$*" >>"$FIXTURE/calls"\n')
    command("sleep", "exit 0\n")
    command("systemctl", """\
case "$*" in
  "stop sddm") test ! -e /etc/sddm.conf.d/zzzz-scottland-once.conf ;;
  "reset-failed sddm") touch "$FIXTURE/reset" ;;
  "start sddm")
    rm "$FIXTURE/reset"
    for file in /etc/sddm.conf.d/*.conf; do cat "$file"; done >"$FIXTURE/effective"
    touch "$FIXTURE/started"
    test "${SCENARIO}" != start-failed ;;
  "restart sddm")
    rm "$FIXTURE/reset"
    test ! -L /etc/sddm.conf.d/zzzz-scottland-once.conf
    touch "$FIXTURE/recovered" ;;
  *is-active*) exit 1 ;;
esac
""")
    command("loginctl", """\
case $1 in
  list-sessions)
    if [ -f "$FIXTURE/started" ] && [ "$SCENARIO" != timeout ]; then
      printf '8 1000 fixtureuser seat0 tty2\\n'
    fi ;;
  show-session)
    case "$4" in
      User) echo "${SESSION_UID:-1000}" ;;
      Seat) echo seat0 ;;
      Service)
        if [ "$2" = 8 ]; then
          echo sddm-autologin
        else
          echo "${SESSION_SERVICE:-sddm}"
        fi ;;
    esac ;;
esac
""")

    def run(*args, **extra):
        env = {
            **os.environ,
            "FIXTURE": scratch,
            "PATH": f"{base / 'bin'}:/usr/bin:/bin",
            "SCENARIO": "success",
            **extra,
        }
        return subprocess.run(
            ["unshare", "-rm", "sh", "-ec", '''
            mount --bind "$FIXTURE/etc" /etc
            mount --bind "$FIXTURE/run" /run
            mount --bind "$FIXTURE/local" /usr/local
            exec "$@"
            ''', "sh", str(HELPER), *args],
            env=env, text=True, capture_output=True, timeout=15,
        )

    result = run("fallback", "5", PKEXEC_UID="1000")
    assert result.returncode == 0, result
    calls = base / "calls"
    assert calls.read_text().endswith("scottland-session-helper fallback-relogin fixtureuser\n")
    calls.unlink()
    for key, value in (("SESSION_UID", "1001"), ("SESSION_SERVICE", "login")):
        result = run("fallback", "5", PKEXEC_UID="1000", **{key: value})
        assert result.returncode == 2 and not calls.exists(), result

    for scenario, status in (("success", 0), ("timeout", 1), ("start-failed", 1)):
        for state in ("started", "recovered", "calls"):
            (base / state).unlink(missing_ok=True)
        result = run("fallback-relogin", "fixtureuser", SCENARIO=scenario)
        assert result.returncode == status, result
        effective = (base / "effective").read_text()
        assert effective.endswith("[Autologin]\nUser=fixtureuser\nSession=omarchy.desktop\nRelogin=false\n"), effective
        assert not temporary.is_symlink() and not list((base / "run").glob("scottland-fallback.*")), scenario
        assert (base / "recovered").exists() == (scenario != "success"), scenario
        assert calls.exists() == (scenario == "success"), scenario
        if calls.exists():
            assert calls.read_text().endswith("scottland-omarchy-compat --notify-in-session 8\n")
        assert preferred.read_text() == "[Autologin]\nSession=scottland.desktop\n", scenario

print("SDDM fallback uses the authenticated user once and recovers on timeout and failed start, and schedules a notice only after PAM success")
