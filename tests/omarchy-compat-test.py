#!/usr/bin/env python3
"""Exercise session admission, the version command and the package cap with disposable command stand-ins."""
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="scottland-compat-") as scratch:
    base = Path(scratch)
    hooks = base / "data/scottland/dev"
    (hooks / "libexec").mkdir(parents=True)
    for name in ("scottland-omarchy-compat", "scottland-compat"):
        (hooks / "libexec" / name).symlink_to(ROOT / "omarchy/libexec" / name)

    def support(*series):
        (hooks / "compat.json").write_text(json.dumps({
            "schema": 1, "help": "https://example.org/help",
            "supported": [{"series": item, "tested": f"{item}.0-1"} for item in series]}))

    support("4.5")
    bin_dir = base / "bin"
    bin_dir.mkdir()
    calls = base / "calls"

    def command(name, body):
        path = bin_dir / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    command("omarchy-version", 'cat "$VERSION_FILE"')
    command("pkexec", 'printf "pkexec %s\\n" "$*" >>"$CALLS"')
    command("wayfire", 'printf "wayfire %s\\n" "$*" >>"$CALLS"')
    command("gdbus", 'printf "wait %s\\n" "$*" >>"$CALLS"')
    command("omarchy-notification-send", 'printf "notify %s\\n" "$*" >>"$CALLS"')
    command("omarchy-notification-dismiss", 'printf "dismiss %s\\n" "$*" >>"$CALLS"')
    command("omarchy-osd", 'printf "osd %s\\n" "$*" >>"$CALLS"')
    command("systemctl", "exit 1")
    command("loginctl", 'printf "%s\\n" "${SESSION_SERVICE:-sddm-autologin}"')
    command("scottland-build-config", 'printf "%s\\n" "$HOME/config.ini"')
    (hooks / "libexec/scottland-build-config").symlink_to(bin_dir / "scottland-build-config")
    version_file = base / "version"
    env = dict(os.environ, HOME=str(base), XDG_DATA_HOME=str(base / "data"),
               XDG_CONFIG_HOME=str(base / "config"), XDG_STATE_HOME=str(base / "state"),
               XDG_RUNTIME_DIR=str(base / "runtime"), VERSION_FILE=str(version_file),
               CALLS=str(calls), PATH=f"{bin_dir}:/usr/bin:/bin", XDG_SESSION_ID="42")
    (base / "runtime").mkdir()

    def run(path, version, **extra):
        version_file.write_text(version + "\n")
        calls.write_text("")
        result = subprocess.run([str(path)], env={**env, **extra}, text=True,
                                capture_output=True, timeout=15)
        return result, calls.read_text()

    launcher = ROOT / "core/session/start-scottland"
    result, invoked = run(launcher, "4.5.8-2")
    assert result.returncode == 0 and "wayfire " in invoked and "pkexec " not in invoked, (result, invoked)

    for version in ("4.7.0-1", "4.6.0rc1-2"):
        result, invoked = run(launcher, version)
        assert result.returncode == 0 and "scottland-session-helper fallback 42" in invoked and "wayfire " not in invoked, (result, invoked)
        assert not (base / ".config/omarchy/hooks/post-boot.d/scottland-compatibility").exists()

    guard = hooks / "libexec/scottland-omarchy-compat"
    calls.write_text("")
    notice = subprocess.run([str(guard), "--notify-in-session", "42"], env=env,
                            text=True, capture_output=True, timeout=15)
    wait, notify = calls.read_text().splitlines()
    assert notice.returncode == 0 and wait == "wait wait --session --timeout 20 org.freedesktop.Notifications", notice
    assert notify.startswith("notify -u critical") and "--transient" in notify, notify
    # The refusal says what happened, why, and what to do.
    for part in ("Scottland did not start", "hasn't been tested with Omarchy 4.6.", "Nothing is lost",
                 "we'll tell you when it's ready", "--action Details", "scottland-compat"):
        assert part in notify, (part, notify)

    calls.write_text("")
    direct = subprocess.run([str(guard), "--notify-in-session", "42"],
                            env={**env, "SESSION_SERVICE": "sddm"}, text=True,
                            capture_output=True, timeout=15)
    assert direct.returncode == 0 and "notify " not in calls.read_text(), direct

    switch = ROOT / "omarchy/bin/scottland-switch"
    # The switch command accepts --to; run it explicitly to observe that it
    # leaves Omarchy's windows and login session untouched on a new series.
    version_file.write_text("5.0.0-1\n")
    calls.write_text("")
    result = subprocess.run([str(switch), "--to", "scottland"], env={**env,
                            "XDG_CURRENT_DESKTOP": "Hyprland", "SCOTTLAND_HOOKS": str(hooks)},
                            text=True, capture_output=True, timeout=15)
    assert result.returncode == 1 and "notify -u critical" in calls.read_text(), result
    assert "pkexec " not in calls.read_text(), "unsupported switch altered the session"

    support("4.5", "4.6")
    for version in ("4.6.3-1", "4.6.0rc1-2", "4.6.0-rc1"):
        result, invoked = run(launcher, version)
        assert result.returncode == 0 and "wayfire " in invoked and "pkexec " not in invoked, (result, invoked)

    result, invoked = run(launcher, "dev (1234567)")
    assert result.returncode == 0 and "scottland-session-helper fallback 42" in invoked and "wayfire " not in invoked, (result, invoked)

    # The version command: the package repositories are stand-ins, the decision is real.
    command("checkupdates", 'test -z "$OFFERED" || printf "%s\\n" "$OFFERED"\nexit "${UPDATES_STATUS:-0}"')
    command("pacman", """
case "$1 $*" in
  -Q*) echo "scottland-omarchy 1-1" ;;
  -Si*) test -n "$AVAILABLE" || exit 1
        printf 'Version         : %s\\nConflicts With  : %s\\n' $AVAILABLE ;;
esac""")

    def ask(*options, installed="4.6.1-1", offered="", available="", **extra):
        version_file.write_text(installed + "\n")
        result = subprocess.run([str(hooks / "libexec/scottland-compat"), "--json", *options],
                                env={**env, "OFFERED": offered, "AVAILABLE": available, **extra},
                                text=True, capture_output=True, timeout=15)
        report = json.loads(result.stdout)
        return (result.returncode, report["supported"], report["action"], report["command"]), report

    for expected, options, setup in (
        ((0, True, "none", None), (), {}),
        ((0, True, "none", None), ("--target", "4.5"), {}),
        ((1, False, "wait", None), ("--target", "4.7"), {}),
        ((1, False, "wait", None), ("--target", "4.10.0-1"), {}),
        ((1, False, "wait", None), ("--target", "4.7.0rc1-1"), {}),
        ((1, False, "upgrade_omarchy", "omarchy update"), (), {"installed": "4.0.6-1"}),
        ((2, None, "report", None), (), {"installed": "dev (1234567)"}),
        ((2, None, "report", None), ("--target", "next"), {}),
        # What omarchy update offers: nothing, a patch, an untested series, and that series
        # together with a newer Scottland that allows it, or one that does not.
        ((0, True, "none", None), ("--next",), {"UPDATES_STATUS": "2"}),
        ((0, True, "none", None), ("--next",), {"offered": "omarchy 4.6.1-1 -> 4.6.2-1"}),
        ((0, True, "none", None), ("--next",), {"offered": "omarchy-settings 4.6.1-1 -> 4.7.0-1"}),
        ((1, False, "wait", None), ("--next",), {"offered": "omarchy 4.6.1-1 -> 4.7.0-1"}),
        ((1, False, "upgrade_scottland", "omarchy update"), ("--next",),
         {"offered": "omarchy 4.6.1-1 -> 4.7.0-1", "available": "2-1 omarchy>=4.8"}),
        ((1, False, "wait", None), ("--next",),
         {"offered": "omarchy 4.6.1-1 -> 4.7.0-1", "available": "2-1 omarchy>=4.7"}),
        ((1, False, "wait", None), ("--next",),
         {"offered": "omarchy 4.6.1-1 -> 4.7.0-1", "available": "2-1 None"}),
        ((2, None, "report", None), ("--next",), {"UPDATES_STATUS": "1"}),
    ):
        answer, report = ask(*options, **setup)
        assert answer == expected, (options, setup, answer, report)
        assert report["reason"] and report["help"] == "https://example.org/help", report
        assert report["supported_series"] == ["4.5", "4.6"], report

    # The daily check: one warning for each untested version offered, then one notice when it is ready.
    old, new = "omarchy 4.6.1-1 -> 4.7.0-1", "omarchy 4.6.1-1 -> 4.7.1-1"
    ready = {"offered": new, "available": "2-1 omarchy>=4.8"}
    for expected, setup in (
        (None, {"UPDATES_STATUS": "2"}),
        (None, {"offered": "omarchy 4.6.1-1 -> 4.6.2-1"}),
        (None, ready),
        ("Wait before updating to Omarchy 4.7", {"offered": old}),
        (None, {"offered": old}),
        (None, {"UPDATES_STATUS": "2"}),
        (None, {"offered": old}),
        ("Wait before updating to Omarchy 4.7", {"offered": new}),
        ("Scottland is ready for Omarchy 4.7", ready),
        (None, ready),
        # Already on the untested version: the refusal covers it, so only the good news is sent.
        (None, {"installed": "4.7.0-1", "UPDATES_STATUS": "2"}),
        (None, {"installed": "4.7.0-1", "offered": "omarchy 4.7.0-1 -> 4.7.1-1"}),
        ("Scottland is ready for Omarchy 4.7",
         {"installed": "4.7.0-1", "UPDATES_STATUS": "2", "available": "2-1 omarchy>=4.8"}),
        (None, {"installed": "dev (1234567)", "UPDATES_STATUS": "2"}),
    ):
        setup = dict(setup)
        version_file.write_text(setup.pop("installed", "4.6.1-1") + "\n")
        calls.write_text("")
        result = subprocess.run([str(guard), "--notify-offered"], text=True, capture_output=True, timeout=15,
                                env={**env, "OFFERED": setup.pop("offered", ""),
                                     "AVAILABLE": setup.pop("available", ""), **setup})
        sent = [line for line in calls.read_text().splitlines() if line.startswith("notify ")]
        assert result.returncode == 0 and len(sent) == bool(expected), (expected, setup, result, sent)
        assert not expected or expected in sent[0], (expected, sent)
        # An earlier warning is cleared before the new notice, so the two never contradict each other.
        assert not expected or calls.read_text().splitlines()[-2:] == [
            "dismiss Wait before updating to Omarchy", sent[0]], calls.read_text()
    # Offline: fail, so the service tries again, and say nothing.
    calls.write_text("")
    version_file.write_text("4.6.1-1\n")
    result = subprocess.run([str(guard), "--notify-offered"], env={**env, "UPDATES_STATUS": "1"},
                            text=True, capture_output=True, timeout=15)
    assert result.returncode == 1 and "notify " not in calls.read_text(), result

    (hooks / "compat.json").write_text("{")
    answer, report = ask()
    assert answer == (2, None, "report", None) and "compat.json" in report["reason"], report
    result, invoked = run(launcher, "4.6.1-1")
    assert "scottland-session-helper fallback 42" in invoked and "wayfire " not in invoked, (result, invoked)

    # The built adapter package refuses exactly the series after the newest supported one, and
    # carries the command and the list it reads.
    package = base / "package"
    staged = subprocess.run(
        ["bash", "-eu", "-c", 'startdir="$1/packaging/arch"; pkgdir="$2"; pkgname=scottland-omarchy\n'
         'source "$startdir/PKGBUILD"; pkgname=scottland-omarchy; package_scottland-omarchy\n'
         'printf "%s\\n" "${conflicts[@]}"', "stage", str(ROOT), str(package)],
        text=True, capture_output=True, timeout=60)
    assert staged.returncode == 0, staged
    shipped = json.loads((package / "usr/lib/scottland/compat.json").read_text())
    major, minor = max(tuple(map(int, row["series"].split("."))) for row in shipped["supported"])
    assert staged.stdout.splitlines() == [f"omarchy>={major}.{minor + 1}"], staged.stdout
    wanted = package / "usr/lib/systemd/user/graphical-session.target.wants/scottland-compat-notice.timer"
    assert wanted.resolve().is_file() and wanted.resolve().with_suffix(".service").is_file(), wanted
    for target, status in ((f"{major}.{minor}", 0), (f"{major}.{minor + 1}", 1)):
        result = subprocess.run([str(package / "usr/bin/scottland-compat"), "--target", target],
                                env=env, text=True, capture_output=True, timeout=15)
        assert result.returncode == status, result

print("Omarchy 4.5 patch starts Scottland; unsupported login and switch return to working Omarchy; "
      "an untested offer is announced once; "
      "the version command and package cap agree on what is supported")
