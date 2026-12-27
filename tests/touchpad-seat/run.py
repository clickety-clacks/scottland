#!/usr/bin/python
"""Exercise saved touchpad state through native libinput in a disposable guest."""
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

from evdev import AbsInfo, InputDevice, UInput, ecodes as e

HERE = Path(__file__).resolve().parent
PAD = "Journey internal touchpad"
MOUSE = "Journey external mouse"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def until(predicate, description):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.05)
    raise RuntimeError(f"Timed out waiting for {description}")


def command(*args):
    return subprocess.check_output(args, text=True, timeout=12)


def ipc(method, data=None):
    reply = json.loads(command(sys.executable, HERE.parent / "wfipc.py", method,
                               json.dumps(data or {})))
    require("error" not in reply, f"{method}: {reply}")
    return reply


def device_present(name):
    return any(item["name"] == name for item in ipc("scottland/input-devices")["devices"])


def record_classification(device, expected):
    command("udevadm", "settle")
    node = device.device.path
    properties = command("udevadm", "info", "--query=property", "--name", node)
    classes = sorted(line for line in properties.splitlines() if line.startswith("ID_INPUT"))
    listing = subprocess.check_output(
        ["libinput", "list-devices"], text=True, timeout=12,
        env={**os.environ, "LC_ALL": "C"})
    libinput = {}
    for block in listing.strip().split("\n\n"):
        fields = {}
        for line in block.splitlines():
            key, separator, value = line.partition(":")
            if separator:
                fields[key.strip()] = value.strip()
        if node in fields.get("Kernel", "").split():
            libinput = fields
            break
    observation = dict(device=device.name, node=node, udev=classes, libinput=libinput)
    print(json.dumps(observation), flush=True)
    with (Path(os.environ["XDG_STATE_HOME"]).parent / "devices.jsonl").open("a") as log:
        print(json.dumps(observation), file=log)
    require(f"ID_INPUT_{expected}=1" in classes, f"{device.name}: expected {expected}")
    require(libinput.get("Device") == device.name and
            "pointer" in libinput.get("Capabilities", "").split(),
            f"{node}: libinput did not identify the named pointer")
    tap = libinput.get("Tap-to-click")
    require(tap in (("enabled", "disabled") if expected == "TOUCHPAD" else ("n/a",)),
            f"{node}: unexpected libinput tap capability for {expected}: {tap}")


def touchpad():
    # A two-button internal PS/2 touchpad with two absolute contacts.
    x = AbsInfo(0, 0, 4000, 0, 0, 40)
    y = AbsInfo(0, 0, 2400, 0, 0, 40)
    axes = [(e.ABS_X, x), (e.ABS_Y, y), (e.ABS_MT_POSITION_X, x),
            (e.ABS_MT_POSITION_Y, y), (e.ABS_MT_SLOT, AbsInfo(0, 0, 1, 0, 0, 0)),
            (e.ABS_MT_TRACKING_ID, AbsInfo(0, 0, 65535, 0, 0, 0))]
    keys = [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_TOUCH, e.BTN_TOOL_FINGER, e.BTN_TOOL_DOUBLETAP]
    return UInput({e.EV_KEY: keys, e.EV_ABS: axes}, name=PAD, bustype=e.BUS_I8042,
                  input_props=[e.INPUT_PROP_POINTER])


def external_mouse():
    return UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT], e.EV_REL: [e.REL_X, e.REL_Y]},
                  name=MOUSE, bustype=e.BUS_USB)


@contextmanager
def process(args, log):
    with log.open("w") as output:
        proc = subprocess.Popen(args, stdout=output, stderr=subprocess.STDOUT)
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def private_socket(directory, pattern, proc):
    def locate():
        require(proc.poll() is None, "Wayfire exited before publishing sockets")
        return next((p for p in directory.glob(pattern) if p.is_socket()), None)
    return until(locate, pattern)


@contextmanager
def session(work, number, config):
    trial = work / f"session-{number}"
    trial.mkdir()
    runtime = trial / "runtime"
    runtime.mkdir(mode=0o700)
    os.environ.update(XDG_RUNTIME_DIR=str(runtime), TMPDIR=str(runtime),
                      SCOTTLAND_SESSION_DIR=str(trial))
    for key in ("WAYFIRE_SOCKET", "_WAYFIRE_SOCKET", "WAYLAND_DISPLAY", "DISPLAY"):
        os.environ.pop(key, None)
    with process(["wayfire", "-c", config], trial / "wayfire.log") as wf:
        os.environ["WAYLAND_DISPLAY"] = private_socket(runtime, "wayland-*", wf).name
        os.environ["WAYFIRE_SOCKET"] = str(private_socket(runtime, "*wayfire*", wf))
        until(lambda: device_present(PAD), PAD)
        client_log = trial / "client.log"
        with process([sys.executable, HERE / "client.py"], client_log) as client:
            until(lambda: any(v.get("title") == "Touchpad seat observer" and v.get("mapped")
                              for v in ipc("window-rules/list-views")), "mapped observer")
            yield client, client_log


def check(observer, phase, device, delivered):
    client, client_log = observer
    before = client_log.stat().st_size
    code = e.BTN_LEFT if device.name == PAD else e.BTN_RIGHT
    button = 1 if code == e.BTN_LEFT else 3
    with closing(InputDevice(device.device.path)) as reader:
        for state in (1, 0):
            device.write(e.EV_KEY, code, state)
            device.syn()
            time.sleep(0.08)
        raw = [event.value for event in reader.read()
               if event.type == e.EV_KEY and event.code == code]
    time.sleep(0.7)
    require(client.poll() is None, "Observer exited")
    with client_log.open("rb") as log:
        log.seek(before)
        lines = [line for line in log.read().decode().splitlines()
                 if line.startswith(("pressed ", "released "))]
    observation = json.dumps(dict(phase=phase, device=device.name, node=device.device.path,
                                  key=code, raw=raw, client=lines))
    with (client_log.parent / "observations.jsonl").open("a") as receipt:
        print(observation, file=receipt)
    print(observation, flush=True)
    require(raw == [1, 0], f"{phase}: missing evdev press/release")
    expected = [f"pressed {button}", f"released {button}"] if delivered else []
    require(lines == expected, f"{phase}: expected {expected}, received {lines}")


@contextmanager
def mouse():
    with external_mouse() as device:
        record_classification(device, "MOUSE")
        until(lambda: device_present(MOUSE), MOUSE)
        # libinput 1.31 and later disable a touchpad for an external mouse only once that
        # mouse sends an event, so use it the way a person would before the checks.
        for step in (1, -1):
            device.write(e.EV_REL, e.REL_X, step)
            device.syn()
        time.sleep(0.08)
        yield device
    until(lambda: not device_present(MOUSE), "external mouse removal")


def journey(work):
    for name in ("home", "state", "config"):
        (work / name).mkdir()
    os.environ.update(HOME=str(work / "home"), XDG_STATE_HOME=str(work / "state"),
                      XDG_CONFIG_HOME=str(work / "config"), SCOTTLAND_SESSION_DIR=str(work),
                      GDK_BACKEND="wayland",
                      WLR_BACKENDS="drm,libinput", LIBSEAT_BACKEND="seatd")
    config = work / "wayfire.ini"
    command("/usr/lib/scottland/libexec/scottland-build-config", "--output", str(config))
    # Run the shipped restore hook on startup without starting desktop services.
    option = "disable_touchpad_while_mouse"
    lines = config.read_text().splitlines()
    require("[input]" in lines and any(line.startswith("scottland_hooks =") for line in lines),
            "Expected the installed Core input and autostart configuration")
    lines = [line for line in lines if not line.startswith(option + " =")]
    lines.insert(lines.index("[input]") + 1, option + " = true")
    config.write_text("\n".join(
        "scottland_hooks = /usr/lib/scottland/autostart.d/03-input-restore"
        if line.startswith("scottland_hooks =") else line for line in lines
    ) + "\n")
    record = work / "state/scottland/input-touchpad.disabled"
    pad = touchpad()
    try:
        record_classification(pad, "TOUCHPAD")
        with session(work, 1, config) as observer:
            check(observer, "conditional without mouse", pad, True)
            with mouse() as other:
                check(observer, "conditional with mouse", pad, False)
                check(observer, "conditional with mouse", other, True)
            check(observer, "conditional after mouse removal", pad, True)
            with mouse() as other:
                command("scottland", "input", "touchpad", "off")
                require(record.read_bytes() == (PAD + "\n").encode(), "Wrong disabled record")
                check(observer, "explicit disable", other, True)
            check(observer, "explicit disable without mouse", pad, False)
            with mouse() as other:
                pad.close()
                until(lambda: not device_present(PAD), "touchpad removal")
                check(observer, "touchpad disconnected", other, True)
                pad = touchpad()
                record_classification(pad, "TOUCHPAD")
                until(lambda: device_present(PAD), "named touchpad reconnect")
                check(observer, "touchpad reconnected", other, True)
            check(observer, "reconnected without mouse", pad, False)
            # Changing the file exercises Wayfire's configuration reload listener.
            config.write_text(config.read_text().replace(option + " = true", option + " = false"))
            def reloaded():
                value = ipc("wayfire/get-config-option", {"option": f"input/{option}"})
                return str(value["value"]).lower() in ("false", "0")
            until(reloaded, "Wayfire reload of the new touchpad option")
            check(observer, "reloaded without mouse", pad, False)
            with mouse() as other:
                check(observer, "after reload", other, True)
        with session(work, 2, config) as observer:
            require(record.read_bytes() == (PAD + "\n").encode(), "Disabled record lost on restart")
            # Verify client readiness on the new session before a negative assertion.
            with mouse() as other:
                check(observer, "restarted session", other, True)
            check(observer, "restarted without mouse", pad, False)
            with mouse() as other:
                command("scottland", "input", "touchpad", "on")
                require(not record.exists(), "Disabled record survived restore")
                check(observer, "restored", pad, True)
                check(observer, "restored", other, True)
    finally:
        pad.close()


if __name__ == "__main__":
    require(len(sys.argv) == 2, "Usage: run.py OUTPUT_DIRECTORY")
    require(subprocess.run(["systemd-detect-virt", "--vm", "--quiet"]).returncode == 0
            and os.geteuid() != 0 and os.access("/dev/uinput", os.W_OK),
            "Run unprivileged in a disposable VM with guest uinput access")
    parent = Path(sys.argv[1]).resolve()
    parent.mkdir(exist_ok=True, parents=True)
    work = Path(tempfile.mkdtemp(prefix="touchpad-seat.", dir=parent))
    print("Evidence directory:", work, flush=True)
    revision = command("git", "-C", HERE, "rev-parse", "HEAD").strip()
    plugin = command("sha256sum", "/usr/lib/wayfire/libscottland.so").strip()
    libinput = command("pacman", "-Q", "libinput").strip()
    (work / "build.txt").write_text(
        f"Checkout {revision}\nInstalled plugin {plugin}\nInstalled {libinput}\n")
    journey(work)
    print("PASS: touchpad seat persistence", flush=True)
