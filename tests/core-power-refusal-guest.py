#!/usr/bin/env python3
"""Run inside the installed Scottland session of a disposable Arch QEMU guest.

Install the Core package from the revision under test and log in as a fresh user
with passwordless guest sudo. Requires foot, wtype, grim, logind,
polkit, and a user systemd manager. From the session run

    python tests/core-power-refusal-guest.py NEW_EVIDENCE_DIRECTORY

Keep omarchy_fixture.py beside this file. Keep result.json, the journal excerpt
and screenshots before discarding the VM.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import time
import uuid

from omarchy_fixture import read_ppm

POWER = Path("/usr/bin/scottland-power")
CLIENT = """
import os, sys
for line in sys.stdin:
    r, g, b = map(int, line.split())
    # Erase the terminal with this input's background color.
    print(f'\\033[48;2;{r};{g};{b}m\\033[2J\\033[H', end='', flush=True)
    with open(sys.argv[1], 'a') as f:
        print(os.getpid(), r, g, b, file=f)
"""


def run(*args, check=True):
    return subprocess.run(args, capture_output=True, text=True, check=check, timeout=15)


def until(observe, description):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        value = observe()
        if value:
            return value
        time.sleep(0.1)
    raise RuntimeError(f"timed out waiting for {description}")


def view(app_id):
    reply = run(sys.executable, Path(__file__).with_name("wfipc.py"), "window-rules/list-views")
    return next((v["id"] for v in json.loads(reply.stdout) if v["app-id"] == app_id), None)


def respond(client, app_id, view_id, evidence, label, rgb):
    rgb_text = " ".join(map(str, rgb))
    run("wtype", rgb_text, "-k", "Return")
    ack = evidence / "input.log"

    def received():
        if client.poll() is not None:
            raise RuntimeError("terminal exited")
        for line in ack.read_text().splitlines() if ack.exists() else []:
            pid, _, color = line.partition(" ")
            if color == rgb_text:
                return int(pid)

    pid = until(received, "client input acknowledgment")
    shot = evidence / f"{label}.ppm"

    def drawn():
        run("grim", "-t", "ppm", shot)
        width, height, data = read_ppm(shot)
        # Sample a 160x120 grid of the capture.
        pixels = [data[o:o + 3] for y in range(0, height, max(1, height // 120))
                  for x in range(0, width, max(1, width // 160))
                  for o in [(y * width + x) * 3]]
        count = sum(max(abs(a-b) for a, b in zip(pixel, rgb)) <= 8 for pixel in pixels)
        return count if count > len(pixels) // 10 else None

    colored = until(drawn, "client color on the composed display")
    if view(app_id) != view_id or client.poll() is not None:
        raise RuntimeError("original client view disappeared")
    return dict(reader_pid=pid, terminal_pid=client.pid, view=view_id,
                rgb=rgb, matching_samples=colored, capture=shot.name)


def refused_logout():
    # Reserve the very timer the public command will request. exec keeps the PID.
    cmd = """
set -eu
unit=scottland-power-logout-$$
systemd-run --user --quiet --collect --unit="$unit" --on-active=1h /usr/bin/true
exec /usr/bin/scottland-power logout
"""
    proc = subprocess.Popen(["/bin/sh", "-c", cmd], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    unit = f"scottland-power-logout-{proc.pid}.timer"
    try:
        _, err = proc.communicate(timeout=20)
        if (proc.returncode != 1 or "could not schedule session logout" not in err
                or unit.removesuffix(".timer") not in err or "already" not in err.lower()):
            raise RuntimeError(f"unexpected logout result ({proc.returncode}): {err}")
        return dict(status=proc.returncode, stderr=err)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        run("systemctl", "--user", "stop", unit)


@contextmanager
def deny_inhibitor(evidence):
    user = json.dumps(pwd.getpwuid(os.getuid()).pw_name)
    rule = evidence / "inhibitor.rules"
    rule.write_text(f"""polkit.addRule(function(action, subject) {{
    if (subject.user == {user} && action.id.indexOf("org.freedesktop.login1.inhibit-") == 0)
        return polkit.Result.NO;
}});
""")
    target = "/etc/polkit-1/rules.d/00-power-refusal-" + uuid.uuid4().hex + ".rules"
    run("sudo", "-n", "install", "-m", "0644", rule, target)
    try:
        def denied():
            probe = run("busctl", "--system", "--allow-interactive-authorization=no", "call",
                        "org.freedesktop.login1", "/org/freedesktop/login1",
                        "org.freedesktop.login1.Manager", "Inhibit", "ssss",
                        "sleep:idle:handle-lid-switch", "Scottland Power", "Shutting down",
                        "block", check=False)
            return probe.returncode != 0 and "denied" in probe.stderr.lower()

        until(denied, "guest logind to deny the inhibitor request")
        yield
    finally:
        run("sudo", "-n", "rm", "--", target)


def refused_shutdown(evidence):
    with deny_inhibitor(evidence):
        proc = subprocess.Popen([POWER, "shutdown"], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        _, err = proc.communicate(timeout=15)
        if proc.returncode:
            raise RuntimeError(f"shutdown worker was not launched: {err}")
        unit = f"scottland-power-shutdown-{proc.pid}.service"

        def worker_failed():
            journal = run("sudo", "-n", "journalctl", "-b", "-o", "cat", "--no-pager",
                          f"_SYSTEMD_USER_UNIT={unit}", "+", f"USER_UNIT={unit}").stdout
            (evidence / "shutdown-worker.log").write_text(journal)
            return ("could not take shutdown inhibitor" in journal and "denied" in journal.lower()
                    and "status=1/FAILURE" in journal)

        until(worker_failed, "worker inhibitor denial and exit status in its journal")
        return dict(command_status=proc.returncode, worker_status=1, unit=unit,
                    journal="shutdown-worker.log")


def journey(evidence, result):
    virt = run("systemd-detect-virt", "--vm").stdout.strip()
    if virt not in {"kvm", "qemu"} or os.getuid() == 0:
        raise RuntimeError("run as the desktop user inside the disposable QEMU guest")
    run("sudo", "-n", "true")
    base = Path("/usr/lib/scottland/tools/base/scottland-power")
    digest = hashlib.sha256(POWER.read_bytes()).hexdigest()
    if hashlib.sha256(base.read_bytes()).hexdigest() != digest:
        raise RuntimeError("installed command differs from the packaged Core binary")
    result.update(package_commit=Path("/usr/share/scottland/source/base.commit").read_text().strip(),
                  command_sha256=digest, vm=virt)
    app_id = "power-refusal-" + uuid.uuid4().hex
    client = subprocess.Popen(["foot", "--config=/dev/null", "--fullscreen", "--app-id", app_id,
                               sys.executable, "-u", "-c", CLIENT, evidence / "input.log"])
    try:
        view_id = until(lambda: view(app_id), "mapped terminal")
        baseline = respond(client, app_id, view_id, evidence, "baseline", (40, 110, 180))
        result["baseline"] = baseline
        for name, action, rgb in [
            ("logout", refused_logout, (160, 80, 50)),
            ("shutdown", lambda: refused_shutdown(evidence), (60, 150, 90)),
        ]:
            result[name] = action()
            response = respond(client, app_id, view_id, evidence, name, rgb)
            result[name]["client"] = response
            if response["reader_pid"] != baseline["reader_pid"]:
                raise RuntimeError("input reader changed")
    finally:
        client.terminate()
        client.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    evidence = parser.parse_args().evidence.resolve()
    evidence.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = {"passed": False}
    os.environ["LC_ALL"] = "C"
    try:
        journey(evidence, result)
        result["passed"] = True
    except Exception as error:
        result["error"] = str(error)
        raise
    finally:
        (evidence / "result.json").write_text(json.dumps(result, indent=2) + "\n")
