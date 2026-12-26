#!/usr/bin/env python3
"""Check that exact clipboard payloads survive paste, history and restore in a private session.

An independent Wayland owner offers mixed-format, large-image and password-marked
clipboards; wl-paste reads every format back from the regular and primary selections."""

import json
import os
from pathlib import Path
import random
import signal
import socket
import struct
import subprocess
import sys
import time
import zlib


REPO = Path(__file__).resolve().parents[1]
MODE = sys.argv[1]
EVIDENCE = Path(sys.argv[2]).resolve()
# Each paste route gets its own folder so no ready, result or log file carries over between modes.
ART = EVIDENCE / MODE
APP = Path(sys.argv[3]).resolve()
CLIPBOARD = REPO / "core/libexec/scottland-clipboard"
EMOJI = REPO / "core/libexec/scottland-emoji"
SOURCE = Path(sys.argv[4]).resolve()
SERVICE = REPO / "build/scottland-clipboardd"
HOOKS = REPO / "build/hooks"
ENV = os.environ.copy()
ENV["SCOTTLAND_HOOKS"] = str(HOOKS)
ENV["PATH"] = f"{EVIDENCE / 'test-bin'}:{HOOKS / 'libexec'}:{ENV.get('PATH', '/usr/bin:/bin')}"
RESULTS = []
CHILDREN = []


def check(name, passed, detail=""):
    RESULTS.append({"name": name, "passed": bool(passed), "detail": detail})
    print(("PASS " if passed else "FAIL ") + name + (f" [{detail}]" if detail else ""), flush=True)
    if not passed:
        raise AssertionError(name + (f": {detail}" if detail else ""))


def ipc(method, data=None):
    path = os.environ.get("WAYFIRE_SOCKET")
    if not path:
        raise RuntimeError("the private compositor session has no IPC socket")
    body = json.dumps({"method": method, "data": data or {}}).encode()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(3)
        connection.connect(path)
        connection.sendall(struct.pack("<I", len(body)) + body)
        size = struct.unpack("<I", read_exact(connection, 4))[0]
        result = json.loads(read_exact(connection, size))
    if isinstance(result, dict) and "error" in result:
        raise RuntimeError(f"Wayfire IPC {method}: {result['error']}")
    return result


def read_exact(connection, size):
    data = bytearray()
    while len(data) < size:
        chunk = connection.recv(size - len(data))
        if not chunk:
            raise OSError("the compositor closed its IPC connection")
        data.extend(chunk)
    return bytes(data)


def focused_app(app_id):
    snapshot = ipc("scottland/desktop-model", {"slice": "desktop"})
    matches = [window for window in snapshot.get("windows", [])
               if window.get("app_id") == app_id and window.get("focused")]
    return matches[0] if len(matches) == 1 else None


def verify_process(process, identity):
    if process.poll() is not None:
        return False
    try:
        return os.getpgid(process.pid) == process.pid and \
            identity in Path(f"/proc/{process.pid}/cmdline").read_bytes().decode(errors="replace")
    except (OSError, ProcessLookupError):
        return False


def stop_owned(process, identity):
    if process.poll() is not None:
        process.wait()
        return
    if not verify_process(process, identity):
        raise RuntimeError(f"refusing to signal an unverified test process {process.pid}")
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=4)
    except subprocess.TimeoutExpired:
        if not verify_process(process, identity):
            raise RuntimeError(f"refusing to force-stop a changed test process {process.pid}")
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=3)


def launch(label, argv, identity):
    stdout = (ART / f"{label}.stdout").open("wb")
    stderr = (ART / f"{label}.stderr").open("wb")
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                               env=ENV, start_new_session=True)
    CHILDREN.append((process, identity, stdout, stderr))
    # The child can be visible in /proc before exec has published its command line.
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if verify_process(process, identity):
            return process
        if process.poll() is not None:
            raise RuntimeError(f"{label} exited with {process.returncode} during startup")
        time.sleep(0.01)
    raise TimeoutError(f"{label} process identity could not be verified after startup")


def wait_for_file(path, label, process=None, identity=None, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            return
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"{label} exited with {process.returncode} before {path.name}")
        if process is not None and not verify_process(process, identity):
            raise RuntimeError(f"{label} process identity changed before {path.name}")
        time.sleep(0.05)
    raise TimeoutError(f"{label} did not produce {path.name}")


def service_call(operation, body=b""):
    socket_path = Path(os.environ["XDG_RUNTIME_DIR"]) / "scottland" / \
        f"clipboard-{Path(os.environ.get('WAYLAND_DISPLAY', 'wayland-0')).name}" / "service.sock"
    request = bytes([operation]) + body
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(8)
        connection.connect(str(socket_path))
        connection.sendall(struct.pack("!I", len(request)) + request)
        size = struct.unpack("!I", read_exact(connection, 4))[0]
        response = read_exact(connection, size)
    if not response:
        raise OSError("the private clipboard service returned an empty reply")
    if response[0]:
        raise RuntimeError(response[1:].decode("utf-8", "replace"))
    return response[1:]


def wait_for_service(process, identity, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"private clipboard service exited with {process.returncode}")
        if not verify_process(process, identity):
            raise RuntimeError("private clipboard service process identity changed")
        try:
            service_call(1)
            return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError("private clipboard service socket did not answer ping")


def wait_for_focus(app_id, process, identity, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{app_id} exited before receiving focus")
        if focused_app(app_id):
            return
        time.sleep(0.05)
    raise TimeoutError(f"{app_id} did not become the focused app")


def run_paste(label, argv, payload, expected):
    result = subprocess.run(argv, input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=ENV, timeout=12, check=False)
    check(label + " paste command", result.returncode == 0,
          f"status={result.returncode} stdout-bytes={len(result.stdout)} "
          f"stderr={result.stderr.decode('utf-8', 'replace').strip()[:180]}")
    result_path = expected[0]
    expected_bytes = expected[1]
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if result_path.is_file():
            observed = result_path.read_bytes()
            if observed == expected_bytes:
                check(label + " observed pasted bytes", True,
                      f"bytes={len(observed)} mode={MODE}")
                return
            if len(observed) >= len(expected_bytes):
                break
        time.sleep(0.05)
    observed = result_path.read_bytes() if result_path.exists() else b""
    check(label + " observed pasted bytes", False,
          f"expected={expected_bytes!r} observed={observed!r} mode={MODE}")


def gtk_case(label, app_id, payload, expected, command):
    ready = ART / f"{label}.ready"
    result = ART / f"{label}.result"
    process = launch(label, [str(APP), app_id, str(ready), str(result), expected.decode("utf-8")],
                     str(APP))
    try:
        wait_for_file(ready, label, process, str(APP))
        wait_for_focus(app_id, process, str(APP))
        run_paste(label, command, payload, (result, expected))
    finally:
        stop_owned(process, str(APP))




TEXT_MIME = "text/plain;charset=utf-8"
SECRET_MIME = "x-kde-passwordManagerHint"


def png(width, height, seed):
    """A real PNG whose random pixels keep it large after compression."""
    rows = random.Random(seed)
    raw = b"".join(b"\0" + rows.randbytes(width * 3) for _row in range(height))

    def chunk(kind, data):
        return struct.pack("!I", len(data)) + kind + data + \
            struct.pack("!I", zlib.crc32(kind + data) & 0xffffffff)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b"")


def history():
    body = service_call(2)
    count = struct.unpack_from("!I", body)[0]
    offset, rows = 4, []
    for _index in range(count):
        entry_id = struct.unpack_from("!Q", body, offset)[0]
        offset += 8
        fields = []
        for _field in range(2):
            size = struct.unpack_from("!I", body, offset)[0]
            fields.append(body[offset + 4:offset + 4 + size])
            offset += 4 + size
        rows.append((entry_id, fields[0].decode(), fields[1]))
    if offset != len(body):
        raise ValueError("the clipboard history list has trailing bytes")
    return rows


def wait_history_front(mime, data, label, timeout=12):
    deadline = time.monotonic() + timeout
    rows = []
    while time.monotonic() < deadline:
        rows = history()
        if rows and rows[0][1] == mime and rows[0][2] == data:
            return rows
        time.sleep(0.05)
    front = (rows[0][1], len(rows[0][2])) if rows else None
    raise TimeoutError(f"{label} never reached the front of history; front={front}")


def paste_bytes(mime=None, primary=False):
    argv = ["wl-paste", "--no-newline"] + (["--primary"] if primary else []) + \
        (["--type", mime] if mime else ["--list-types"])
    result = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV,
                            timeout=12, check=False)
    if result.returncode:
        raise RuntimeError(f"wl-paste {' '.join(argv[2:])} failed: "
                           f"{result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def offered(primary=False):
    return set(paste_bytes(primary=primary).decode().split())


def check_selection(label, formats, primary=False):
    types = offered(primary)
    check(label + " offers every original format", set(formats) <= types,
          f"missing={sorted(set(formats) - types)}")
    for mime, data in formats.items():
        observed = paste_bytes(mime, primary)
        check(f"{label} {mime} bytes match the original", observed == data,
              f"expected-bytes={len(data)} observed-bytes={len(observed)}")


def start_source(label, selection, formats):
    directory = ART / label
    directory.mkdir(mode=0o700)
    arguments = []
    for index, (mime, data) in enumerate(formats.items()):
        path = directory / f"format-{index}"
        path.write_bytes(data)
        arguments += [mime, str(path)]
    ready = directory / "ready"
    process = launch(label, [str(SOURCE), selection, str(ready)] + arguments, str(SOURCE))
    wait_for_file(ready, label, process, str(SOURCE))
    return process


def wait_served(label, mimes, timeout=12):
    """Wait until the clipboard service has read each format from an outside owner."""
    log = ART / f"{label}.stdout"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        served = set(log.read_text().split("send ")[1:]) if log.exists() else set()
        if {mime + "\n" for mime in mimes} <= served:
            service_call(1)
            return
        time.sleep(0.05)
    raise TimeoutError(f"the clipboard service did not read every {label} format")


def wait_exit(process, label, timeout=8):
    try:
        status = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        status = None
    check(label + " owner was replaced and exited", status == 0, f"status={status}")


def copy_only(data):
    result = subprocess.run([str(CLIPBOARD), "copy-text", "--copy-only"], input=data,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV, timeout=12,
                            check=False)
    check("copy-only " + data.decode(), result.returncode == 0, f"status={result.returncode}")


def emoji_restore_case(label, regular, primary=None):
    """Paste an emoji over an outside clipboard, then read back every original byte."""
    before = history()
    regular_owner = start_source(label + "-regular", "regular", regular)
    wait_served(label + "-regular", regular)
    primary_owner = start_source(label + "-primary", "primary", primary) if primary else None
    ingested = history()
    gtk_case(label + "-paste", "org.scottland.test." + label.replace("-", ""),
             b"unused-clipboard", "😀".encode("utf-8"), [str(EMOJI)])
    wait_exit(regular_owner, label + " regular")
    check_selection(label + " restored regular selection", regular)
    if primary:
        if MODE == "default":
            wait_exit(primary_owner, label + " primary")
        else:
            check(label + " fallback leaves the primary owner alone", primary_owner.poll() is None)
        check_selection(label + " restored primary selection", primary, primary=True)
        check(label + " regular and primary selections stay distinct",
              paste_bytes(TEXT_MIME) != paste_bytes(TEXT_MIME, primary=True))
    after = history()
    check(label + " paste and restore add no history", after == ingested,
          f"before={len(ingested)} after={len(after)}")
    check(label + " temporary emoji is not in history",
          all(row[2] != "😀".encode("utf-8") for row in after))
    return before, after


def payload_cases():
    tag = MODE.encode()
    image = png(1200, 1200, MODE + "-mixed")
    regular = {TEXT_MIME: b"regular small text " + tag + " ✓".encode(), "image/png": image,
               "application/x-scottland-test": b"\0\1binary\xff" + tag}
    primary = {TEXT_MIME: b"primary text " + tag,
               "application/x-scottland-primary": random.Random(MODE).randbytes(65536)}
    before, after = emoji_restore_case("mixed", regular, primary)
    check("mixed text entry was recorded once with its exact bytes",
          after[0][1:] == (TEXT_MIME, regular[TEXT_MIME]) and len(after) == min(len(before) + 1, 50),
          f"before={len(before)} after={len(after)}")

    image_only = png(1400, 1000, MODE + "-image")
    owner = start_source("image-only", "regular", {"image/png": image_only})
    rows = wait_history_front("image/png", image_only, "large image")
    check("large image history entry keeps exact bytes", rows[0][2] == image_only,
          f"bytes={len(image_only)}")
    image_id, count = rows[0][0], len(rows)
    copy_only(b"between " + tag)
    wait_exit(owner, "image-only")
    service_call(6, struct.pack("!QBQ", image_id, 0, 0))
    check_selection("selected history image", {"image/png": image_only})
    rows = history()
    check("selecting a history entry moves it without duplicating",
          rows[0][0] == image_id and len(rows) == count + 1 - (count == 50),
          f"front={rows[0][0]} expected={image_id} count={len(rows)}")

    same = b"same bytes from two owners " + tag
    first = start_source("dedup-first", "regular", {TEXT_MIME: same})
    first_id = wait_history_front(TEXT_MIME, same, "first owner")[0][0]
    copy_only(b"dedup spacer " + tag)
    wait_exit(first, "dedup-first")
    count = len(history())
    second = start_source("dedup-second", "regular", {TEXT_MIME: bytes(same)})
    rows = wait_history_front(TEXT_MIME, same, "second owner")
    check("equal content from a new owner reuses the history entry",
          rows[0][0] == first_id and len(rows) == count and
          sum(row[2] == same for row in rows) == 1,
          f"front={rows[0][0]} first={first_id} count={len(rows)} expected={count}")
    copy_only(b"dedup done " + tag)
    wait_exit(second, "dedup-second")

    secret = {TEXT_MIME: b"hunter2 password proof " + tag, SECRET_MIME: b"secret\n"}
    _before, after = emoji_restore_case("secret", secret)
    check("password-marked text is never recorded",
          all(row[2] != secret[TEXT_MIME] for row in after))

    snapshot = subprocess.run([str(CLIPBOARD), "snapshot"], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=ENV, timeout=12, check=False)
    snapshot_id = snapshot.stdout.decode().strip()
    check("snapshot of the restored clipboard", snapshot.returncode == 0 and snapshot_id.isdigit(),
          f"status={snapshot.returncode}")
    for attempt in ("first", "repeated"):
        released = subprocess.run([str(CLIPBOARD), "release", snapshot_id], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=ENV, timeout=12, check=False)
        check(f"{attempt} snapshot release succeeds", released.returncode == 0,
              f"status={released.returncode}")
    try:
        service_call(9, struct.pack("!QQI", 0, int(snapshot_id), 4) + b"gone")
        stale = ""
    except RuntimeError as error:
        stale = str(error)
    check("a released snapshot cannot be pasted", "no longer available" in stale, stale)
    check_selection("clipboard after released snapshot", secret)


def main():
    if MODE not in ("default", "fallback"):
        raise ValueError("mode must be default or fallback")
    ART.mkdir(mode=0o700)
    service = launch("clipboard-service", [str(SERVICE)], str(SERVICE))
    wait_for_service(service, str(SERVICE))
    check("private clipboard service responds", True, f"pid={service.pid}")

    flag = os.environ.get("SCOTTLAND_TEST_DISABLE_PRIMARY_SELECTION") == "1"
    check("test session selects the requested paste route", flag == (MODE == "fallback"),
          f"mode={MODE} forced-fallback={flag}")

    payload_cases()

    (ART / f"{MODE}-results.json").write_text(json.dumps(RESULTS, indent=2) + "\n",
                                               encoding="utf-8")
    check("all payload scenarios passed", all(row["passed"] for row in RESULTS),
          f"assertions={len(RESULTS)} mode={MODE}")


try:
    main()
finally:
    for process, identity, stdout, stderr in reversed(CHILDREN):
        try:
            stop_owned(process, identity)
        finally:
            stdout.close()
            stderr.close()
