#!/usr/bin/env python3
"""Exercise O18 and O35 in a disposable stock Omarchy guest.

Run on an allocated x86_64 KVM host: python3 tests/omarchy-installed-gui.py
--fixture DIR --source-sha INSTALLER_COMMIT --output FRESH_DIR. The fixture
has the image/, candidate/ and fixtures/ inputs of omarchy-vm-release-check.
The guest needs grim, ffmpeg and tesseract with English data. The run changes
only the guest's clock, graphical session and user settings.

With --flavorings ARCHIVE --flavorings-revision COMMIT, a third result is
recorded after O35 and O18 are saved: the Flavorings source archive is
installed with make install, its make test-installed runs, and a real key
press and left click in a fullscreen terminal read the installed theme CLI
and session defaults. Its failure never changes the O18 or O35 results.
"""
import argparse
import csv
import contextlib
import importlib.util
import json
from pathlib import Path
import shlex
import struct
import subprocess
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent


def load(filename):
    spec = importlib.util.spec_from_file_location(filename.stem, filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


vm = load(HERE / "omarchy-vm-version-test.py")
release = load(HERE / "omarchy-vm-release-check.py")


def observe(description, probe, seconds=45):
    deadline = time.monotonic() + seconds
    while True:
        value = probe()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Timed out waiting for {description}")
        time.sleep(.5)


def desktop(machine, *args):
    return machine.run(shlex.join(["scottland-exec", "--", *args]))


def notification(machine, out):
    # Check the real bus owner before sending. A core fallback waiter could
    # otherwise execute a command even when the adapter's shell is absent.
    owner = desktop(machine, "sh", "-ec", '''
        pid=$(busctl --user call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus GetConnectionUnixProcessID s org.freedesktop.Notifications | cut -d' ' -f2)
        quickshell list -a -j | jq -ce --argjson pid "$pid" --arg path "$OMARCHY_PATH/shell/shell.qml" '.[] | select(.pid == $pid and .config_path == $path)'
    ''')
    home = machine.run('printf %s "$HOME"')
    receiver = home + "/gui-test/record"
    receipt = home + "/gui-test/invocation.json"
    args = ["two words", "literal*"]
    # The other button is the default body action. Only the named button
    # should invoke our recorder.
    machine.run("cat > ~/gui-test/record <<'PYTHON'\n"
                "#!/usr/bin/python3\nimport json, sys, time\nfrom pathlib import Path\n"
                "pending = Path(__file__).with_name('pending.json')\n"
                "pending.write_text(json.dumps({'argv': sys.argv, 'received_ns': time.time_ns()}))\n"
                "pending.replace(pending.with_name('invocation.json'))\n"
                "PYTHON\nchmod +x ~/gui-test/record")
    desktop(machine, "scottland-notify", "send", "-u", "critical", "-t", "0",
            "Adapter test", "Choose the receipt", "--action", "Ignore", "/usr/bin/true",
            "--action", "Collect", receiver, *args)

    def locate_button():
        # Capture and locate the label in the guest's displayed frame.
        rows = desktop(machine, "sh", "-ec", '''
            grim "$HOME/gui-test/card.png"
            tesseract "$HOME/gui-test/card.png" stdout --psm 11 tsv 2>/dev/null
        ''')
        return next((row for row in csv.DictReader(rows.splitlines(), delimiter="\t")
                     if row["text"].casefold() == "collect"), None)

    row = observe("visible Collect button", locate_button)
    raw = subprocess.check_output(machine.command("cat ~/gui-test/card.png"))
    (out / "O35-card.png").write_bytes(raw)
    width, height = struct.unpack(">II", raw[16:24])
    x = int(row["left"]) + int(row["width"]) // 2
    y = int(row["top"]) + int(row["height"]) // 2
    motion = [{"type": "abs", "data": {"axis": axis, "value": round(coord * 32767 / (size - 1))}}
              for axis, coord, size in [("x", x, width), ("y", y, height)]]
    machine.qmp(("input-send-event", {"events": motion}))
    before_click = int(machine.run("test ! -e " + shlex.quote(receipt) + " && date +%s%N"))
    for down in (True, False):
        machine.qmp(("input-send-event", {"events": [{"type": "btn", "data": {"down": down, "button": "left"}}]}))
    machine.wait("notification executable receipt", "test -s " + shlex.quote(receipt), 15)
    raw_receipt = subprocess.check_output(machine.command("cat " + shlex.quote(receipt)))
    (out / "O35-invocation.json").write_bytes(raw_receipt)
    observed = json.loads(raw_receipt)
    if observed["argv"] != [receiver, *args] or observed["received_ns"] < before_click:
        raise RuntimeError(f"Unexpected invocation {observed!r}")
    return {"shell": json.loads(owner), "pointer": [x, y], "before_click_ns": before_click, **observed}


def install_sunlight(machine):
    # The stock README route installs core and the adapter. Sunlight is an
    # optional split package in the same signed release fixture.
    return machine.run(r"""set -euo pipefail
        read -r _ version < <(pacman -Q scottland)
        cd ~/release/candidate
        archive=$(jq -er --arg name "scottland-sunlight-$version-any.pkg.tar.zst" '
            .files | keys | map(select(split("/")[-1] == $name)) |
            if length == 1 then first else error("expected one matching Sunlight archive") end
        ' manifest.json)
        printf '[options]\nArchitecture = auto\nLocalFileSigLevel = Required TrustedOnly\n' > ~/gui-test/sunlight.conf
        sudo /usr/bin/pacman --config ~/gui-test/sunlight.conf -U --noconfirm "$archive" >&2
        pacman -Qo /usr/lib/scottland/libexec/scottland-solar-theme
        pacman -Qo /usr/lib/scottland/autostart.d/07-solar-theme
        sha256sum "$archive" "$archive.sig"
    """)


def restart_session(machine):
    old = machine.run("pgrep -u \"$USER\" -x wayfire")
    machine.run("sudo systemctl restart display-manager")
    machine.wait("new Scottland compositor", f'pid=$(pgrep -u "$USER" -x wayfire) && test "$pid" != {shlex.quote(old)} && scottland-exec -- omarchy-shell shell ping', 150)
    return {"compositor_before": old, "compositor_after": machine.run('pgrep -u "$USER" -x wayfire')}


def wallpaper(machine, out):
    # Use the equator at a fixed longitude. Move the VM just before each
    # boundary, then let the installed timer expire as the guest clock ticks.
    # The scheduler's event file is observed only, never injected.
    machine.run("sudo timedatectl set-ntp false && sudo date -u -s '2026-06-21 12:00:00' >/dev/null")
    machine.run("""mkdir -p ~/.config/scottland
printf '[solar]\\nenabled=true\\nallow_ip=false\\nlocation_set=true\\nlatitude=0\\nlongitude=0\\n' > ~/.config/scottland/solar.ini.new
mv ~/.config/scottland/solar.ini.new ~/.config/scottland/solar.ini""")
    # Start a fresh graphical login so its normal autostart loads the newly
    # installed scheduler with the enabled guest configuration.
    restart_session(machine)
    history = []

    def period(mode, expected_boundary=None):
        path = "~/.local/state/scottland/solar-transition.json"
        machine.wait("acknowledged " + mode + " transition",
                     f"""jq -e '.enabled and .mode == "{mode}" and .consumer_ack != null and
                         .consumer_ack == (.consumer_delivery_id // .transition_id)' {path}""", 90)
        event = json.loads(machine.run("cat " + path))
        if expected_boundary is not None and event["schedule_transition_id"] != expected_boundary:
            raise RuntimeError(f"Expected boundary {expected_boundary}, observed {event}")
        history.append({"mode": mode, "transition": event["transition_id"], "observed": machine.run("date -u -Iseconds")})

    def displayed(mode, phase):
        color = colors[mode]
        # Look for the selected color across the desktop, allowing for the
        # bar, cursor, and other small surfaces that cover the wallpaper.
        def matches():
            values = desktop(machine, "bash", "-ec", """
                set -o pipefail
                grim "$HOME/gui-test/background.png"
                ffmpeg -loglevel error -i "$HOME/gui-test/background.png" -vf 'scale=16:16:flags=neighbor' -frames:v 1 -f rawvideo -pix_fmt rgb24 - | od -An -v -tu1
            """)
            channels = bytes(map(int, values.split()))
            if len(channels) != 16 * 16 * 3:
                raise ValueError("Incomplete desktop sample")
            pixels = zip(channels[::3], channels[1::3], channels[2::3])
            count = sum(max(abs(a-b) for a, b in zip(color, pixel)) <= 12 for pixel in pixels)
            return count if count > 128 else None

        count = observe(mode + " wallpaper pixels", matches)
        frame = subprocess.check_output(machine.command("cat ~/gui-test/background.png"))
        (out / f"O18-{phase}.png").write_bytes(frame)
        history.append({"phase": phase, "expected_rgb": color, "matching_samples_of_256": count})

    def select(mode):
        image = machine.run('printf %s "$HOME/gui-test/' + mode + '.png"')
        rgb = bytes(colors[mode]).hex()
        machine.run(shlex.join(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                                "color=c=0x" + rgb + ":s=128x128", "-frames:v", "1", image]))
        desktop(machine, "omarchy", "theme", "bg", "set", image)
        displayed(mode, "selected-" + mode)

    def tick(next_mode):
        # Locate the next real deadline using the installed solar calendar;
        # success depends on its independently rendered effect.
        script = """from datetime import datetime, timezone
import runpy
cal = runpy.run_path('/usr/lib/scottland/libexec/scottland-solar-theme')
mode, boundary, at = cal['next_solar_transition'](datetime.now(timezone.utc), 0, 0)
print(mode, boundary, int(at.timestamp()))"""
        mode, boundary, stamp = machine.run(shlex.join(["python3", "-c", script])).split()
        if mode != next_mode:
            raise RuntimeError(f"Unexpected next solar event {mode}")
        armed = machine.run(f"sudo date -u -s @{int(stamp)-12} -Iseconds")
        history.append({"next_mode": next_mode, "clock_set_to": armed, "scheduled_boundary": boundary})
        period(next_mode, boundary)

    colors = {"light": (42, 194, 83), "dark": (184, 43, 170)}
    period("light")
    select("light")
    tick("dark")
    select("dark")
    tick("light")
    displayed("light", "restored-light")
    # Restart the graphical login in this guest. Verify a different
    # compositor before sampling, so a stale pre-restart frame cannot pass.
    history.append(restart_session(machine))
    period("light")
    displayed("light", "restarted-light")
    tick("dark")
    displayed("dark", "restored-dark")
    return history


def flavorings(machine, out, archive):
    observations = {}
    machine.send([archive, HERE / "omarchy-flavorings-terminal.py"], "~/flavorings")
    work = machine.run('printf %s "$HOME/flavorings"')
    observations["install"] = machine.run(
        "cd ~/flavorings && mkdir source && tar -xzf " + shlex.quote(archive.name)
        + " -C source && cd source && sudo make install 2>&1")
    observations["test_installed"] = machine.run("cd ~/flavorings/source && make test-installed 2>&1", timeout=900)
    terminal = shlex.join(["python3", work + "/omarchy-flavorings-terminal.py", work])
    # Reach the user manager through the desktop session's bus. The unit does
    # not inherit this shell's environment, so scottland-exec runs inside it.
    machine.run(shlex.join(["systemd-run", "--user", "--collect", "--unit=flavorings-gui",
                            "/usr/bin/scottland-exec", "--", "foot", "--fullscreen", "--app-id=flavorings.gui",
                            "--title=Flavorings session settings", "sh", "-c", terminal]), session=True)
    machine.wait("visible Flavorings terminal",
                 "test -e ~/flavorings/keyboard-ready && scottland-exec -- scottland-ctl windows | grep -F flavorings.gui", 40)
    machine.shot("Flavorings-before-input")
    machine.keys("t")
    machine.wait("theme displayed after keyboard input", "test -e ~/flavorings/pointer-ready", 20)
    machine.shot("Flavorings-keyboard-theme")
    # The window is fullscreen, so the centre of the tablet lands inside it.
    machine.qmp(("input-send-event", {"events": [{"type": "abs", "data": {"axis": axis, "value": 16384}}
                                                 for axis in ("x", "y")]}))
    for down in (True, False):
        machine.qmp(("input-send-event", {"events": [{"type": "btn", "data": {"down": down, "button": "left"}}]}))
    machine.wait("installed defaults displayed after pointer click", "test -s ~/flavorings/inputs.json", 20)
    raw = subprocess.check_output(machine.command("cat ~/flavorings/inputs.json"))
    (out / "Flavorings-inputs.json").write_bytes(raw)
    observations["inputs"] = json.loads(raw)
    machine.shot("Flavorings-pointer-defaults")
    return observations


def flavorings_steps(machine, out, archive, scratch):
    """Run each tests/gui/*.py step shipped in the installed Flavorings archive.

    Steps run here, in the QEMU driver job, and act on the disposable guest
    only through Machine. Each step's run(machine, out, restart_session=...)
    becomes its own result; a step that fails to load or run is recorded as
    a failure and the remaining steps still run.
    """
    results = {}
    target = scratch / "flavorings-steps"
    try:
        with tarfile.open(archive) as tar:
            members = sorted((m for m in tar.getmembers()
                              if m.isfile() and m.name.startswith("tests/gui/") and m.name.endswith(".py")
                              and m.name.count("/") == 2), key=lambda m: m.name)
            tar.extractall(target, members=members, filter="data")
    except Exception as err:
        return {"Flavorings-steps": {"status": "fail", "error": "loading steps: " + str(err)}}
    for member in members:
        key = "Flavorings-" + Path(member.name).stem
        try:
            step = load(target / member.name)
            results[key] = {"status": "pass", "observations": step.run(machine, out, restart_session=restart_session)}
        except Exception as err:
            results[key] = {"status": "fail", "error": str(err)}
            with contextlib.suppress(Exception):
                machine.shot(key + "-failure")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--flavorings", type=Path, help="Flavorings source archive (.tar.gz)")
    parser.add_argument("--flavorings-revision", help="commit the Flavorings archive was made from")
    args = parser.parse_args()
    if bool(args.flavorings) != bool(args.flavorings_revision):
        parser.error("--flavorings and --flavorings-revision go together")
    base = args.fixture.resolve()
    out = args.output.resolve()
    out.mkdir(parents=True)
    report = {"installer_revision": args.source_sha, "driver_sha256": release.digest(Path(__file__)),
              "results": {key: {"status": "not_run"} for key in ("O18", "O35")}}
    if args.flavorings:
        report["flavorings"] = {"revision": args.flavorings_revision,
                                "archive_sha256": release.digest(args.flavorings.resolve())}
        report["results"]["Flavorings"] = {"status": "not_run"}
    result_file = out / "result.json"
    try:
        image = base / "image"
        subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=image, check=True)
        if release.digest(image / "base.qcow2") != release.BASE_SHA:
            raise ValueError("Unexpected stock image")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = release.payload(base / "candidate", base / "fixtures", root / "release", args.source_sha)
            archive = root / "install.tar"
            with tarfile.open(archive, "w") as tar:
                tar.add(payload, arcname="release")
            machine = vm.Machine(image, root, out, tablet=True)
            try:
                vm.Test(machine, args).boot()
                machine.send([archive], "~/gui-test")
                machine.run("tar -xf ~/gui-test/install.tar -C ~ && python3 ~/release/guest.py readme", timeout=750)
                install = json.loads(machine.run("cat ~/release/result.json"))
                report["install"] = install
                if install["status"] != "pass":
                    raise RuntimeError("Signed installer failed: " + install.get("error", "unknown"))
                report["packages"] = machine.run("pacman -Q scottland scottland-omarchy omarchy")
                report["package_source"] = machine.run("cat /usr/share/scottland/source/base.commit")
                # The fixture validated the install with a temporary terminal;
                # wait until it exits before observing the unobstructed desktop.
                machine.wait("install proof window to close", "! pgrep -f '[f]oot --app-id=scottland.release.proof'", 120)
                for name, journey in [("O35", notification), ("O18", wallpaper)]:
                    try:
                        if name == "O18":
                            report["sunlight_install"] = install_sunlight(machine)
                        report["results"][name] = {"status": "pass", "observations": journey(machine, out)}
                    except Exception as err:
                        report["results"][name] = {"status": "fail", "error": str(err)}
                        with contextlib.suppress(Exception):
                            machine.shot(name + "-failure")
                # Save O35 and O18 before Flavorings changes the guest.
                result_file.write_text(json.dumps(report, indent=2) + "\n")
                (out / "O18-O35-result.json").write_text(json.dumps(report, indent=2) + "\n")
                if args.flavorings:
                    try:
                        report["results"]["Flavorings"] = {
                            "status": "pass", "observations": flavorings(machine, out, args.flavorings.resolve())}
                    except Exception as err:
                        report["results"]["Flavorings"] = {"status": "fail", "error": str(err)}
                        with contextlib.suppress(Exception):
                            report["results"]["Flavorings"]["terminal_error"] = machine.run(
                                "cat ~/flavorings/terminal-error.txt", check=False)
                        with contextlib.suppress(Exception):
                            machine.shot("Flavorings-failure")
                    # Steps the same Flavorings archive ships in tests/gui/ run
                    # after a passing base phase, each recorded as its own result.
                    if report["results"]["Flavorings"]["status"] == "pass":
                        # Close the base phase's fullscreen terminal so steps start on a clear desktop.
                        machine.run("systemctl --user stop flavorings-gui", session=True, check=False)
                        report["results"].update(flavorings_steps(machine, out, args.flavorings.resolve(), root))
                    # The Flavorings owner's own receipt, beside the shared one.
                    outcome = report["results"]["Flavorings"]
                    pilot = {"flavorings": args.flavorings_revision, "status": outcome["status"],
                             "inputs": outcome.get("observations", {}).get("inputs"),
                             "screenshots": {f.name: release.digest(f) for f in sorted(out.glob("[0-9][0-9]-Flavorings-*.png"))}}
                    if "error" in outcome:
                        pilot["error"] = outcome["error"]
                    steps = {key: value for key, value in report["results"].items() if key.startswith("Flavorings-")}
                    if steps:
                        pilot["steps"] = steps
                    (out / "pilot.json").write_text(json.dumps(pilot, indent=2) + "\n")
            finally:
                machine.stop()
    except Exception as err:
        report["setup_error"] = str(err)
        raise
    finally:
        result_file.write_text(json.dumps(report, indent=2) + "\n")
    return int(any(item["status"] != "pass" for item in report["results"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
