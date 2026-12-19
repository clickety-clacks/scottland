#!/usr/bin/env python3
"""Exercise picker stdin and selection through the recorded Scottland session."""

import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import unittest


REPO = Path(__file__).resolve().parents[1]
PICKER = REPO / "core/libexec/scottland-list-picker"


def read_exact(connection, size):
    data = bytearray()
    while len(data) < size:
        part = connection.recv(size - len(data))
        if not part:
            raise AssertionError("picker closed its Wayfire IPC connection early")
        data.extend(part)
    return bytes(data)


def fake_wayfire(path, failures, ready):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(path))
            server.listen(1)
            server.settimeout(5)
            ready.set()
            with server.accept()[0] as probe:
                if probe.recv(1):
                    raise AssertionError("session liveness probe sent data")
            for _ in range(2):
                with server.accept()[0] as connection:
                    size = struct.unpack("<I", read_exact(connection, 4))[0]
                    request = json.loads(read_exact(connection, size))
                    if request["method"] == "window-rules/get-focused-output":
                        reply = {"info": {"id": 7}}
                    elif request["method"] == "window-rules/list-outputs":
                        reply = [{"id": 7, "name": "fixture-output"}]
                    else:
                        raise AssertionError(f"unexpected Wayfire request: {request!r}")
                    payload = json.dumps(reply).encode("utf-8")
                    connection.sendall(struct.pack("<I", len(payload)) + payload)
    except BaseException as error:
        failures.append(error)


class ListPickerSessionEntryTest(unittest.TestCase):
    def setUp(self):
        build = REPO / "build"
        build.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="lp-", dir=build)
        self.root = Path(self.temp.name)
        # Keep the Unix socket short even when this test runs from a nested worktree.
        self.socket_temp = tempfile.TemporaryDirectory(prefix="lp-sock-")
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.libexec = self.root / "libexec"
        self.libexec.mkdir()
        shutil.copy2(PICKER, self.libexec / PICKER.name)
        (self.libexec / PICKER.name).chmod(0o755)
        self.qs_log = self.root / "qs.json"
        self.socket_path = Path(self.socket_temp.name) / "w"
        widget = Path(os.environ.get(
            "SCOTTLAND_WIDGET_TEST_BIN", REPO / "build/tools/bin/scottland-widget"
        )).resolve()
        self.assertTrue(widget.is_file(), "build the Rust tools before running this test")
        (self.bin / "scottland-widget").symlink_to(widget)

        qs = self.bin / "qs"
        qs.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os\n"
            "from pathlib import Path\n"
            "entries = json.loads(Path(os.environ['SCOTTLAND_LIST_PICKER_INPUT']).read_text())\n"
            "Path(os.environ['PICKER_TEST_QS_LOG']).write_text(json.dumps({"
            "'entries': entries, 'prompt': os.environ['SCOTTLAND_LIST_PICKER_PROMPT'], "
            "'show_empty': os.environ['SCOTTLAND_LIST_PICKER_SHOW_EMPTY']}))\n"
            "if entries: Path(os.environ['SCOTTLAND_LIST_PICKER_RESULT']).write_text('1')\n"
            "if not os.environ.get('PICKER_TEST_SUPPRESS_READY'):\n"
            "    Path(os.environ['SCOTTLAND_LIST_PICKER_READY']).write_text('ready')\n",
            encoding="utf-8",
        )
        qs.chmod(0o755)

        self.env = os.environ.copy()
        self.env.pop("WAYFIRE_SOCKET", None)
        self.env.pop("SCOTTLAND_EXEC", None)
        self.env["PATH"] = f"{self.bin}:{self.env['PATH']}"
        self.env["XDG_RUNTIME_DIR"] = str(self.runtime)
        self.env.pop("SCOTTLAND_HOOKS", None)
        self.env.pop("SCOTTLAND_SESSION_DIR", None)
        recorded = self.runtime / "scottland"
        recorded.mkdir()
        (recorded / "wayland-test.env").write_bytes(
            f"WAYFIRE_SOCKET={self.socket_path}\0"
            f"XDG_RUNTIME_DIR={self.runtime}\0"
            f"PATH={self.env['PATH']}\0"
            f"PICKER_TEST_QS_LOG={self.qs_log}\0".encode()
        )

    def tearDown(self):
        self.socket_temp.cleanup()
        self.temp.cleanup()

    def run_picker(self, input_bytes, *args, env=None):
        return subprocess.run(
            [str(self.libexec / PICKER.name), *args],
            input=input_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env or self.env,
            timeout=8,
            check=False,
        )

    def test_nonempty_stdin_survives_automatic_session_entry(self):
        failures = []
        ready = threading.Event()
        server = threading.Thread(target=fake_wayfire, args=(self.socket_path, failures, ready), daemon=True)
        server.start()
        self.assertTrue(ready.wait(2), "fake Wayfire socket did not start")
        result = self.run_picker(b"alpha\nbeta\n", "--prompt", "Choose one")
        server.join(timeout=6)

        self.assertFalse(server.is_alive(), "fake Wayfire did not receive the output queries")
        self.assertEqual(failures, [])
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"beta\n", b""))
        self.assertEqual(
            json.loads(self.qs_log.read_text(encoding="utf-8")),
            {"entries": ["alpha", "beta"], "prompt": "Choose one", "show_empty": "0"},
        )

    def test_empty_input_cancels_without_entering_a_session(self):
        result = self.run_picker(b"")

        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))
        self.assertFalse(self.qs_log.exists(), "empty input must not start the picker UI")

    def test_show_empty_opens_an_empty_picker_and_returns_cancel_after_dismissal(self):
        failures = []
        ready = threading.Event()
        server = threading.Thread(target=fake_wayfire, args=(self.socket_path, failures, ready), daemon=True)
        server.start()
        self.assertTrue(ready.wait(2), "fake Wayfire socket did not start")
        result = self.run_picker(b"", "--show-empty", "--prompt", "Clipboard history")
        server.join(timeout=6)

        self.assertFalse(server.is_alive(), "fake Wayfire did not receive the output queries")
        self.assertEqual(failures, [])
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))
        self.assertEqual(
            json.loads(self.qs_log.read_text(encoding="utf-8")),
            {"entries": [], "prompt": "Clipboard history", "show_empty": "1"},
        )

    def test_show_empty_does_not_change_nonempty_selection(self):
        failures = []
        ready = threading.Event()
        server = threading.Thread(target=fake_wayfire, args=(self.socket_path, failures, ready), daemon=True)
        server.start()
        self.assertTrue(ready.wait(2), "fake Wayfire socket did not start")
        result = self.run_picker(b"alpha\nbeta\n", "--show-empty")
        server.join(timeout=6)

        self.assertFalse(server.is_alive(), "fake Wayfire did not receive the output queries")
        self.assertEqual(failures, [])
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"beta\n", b""))
        self.assertEqual(json.loads(self.qs_log.read_text(encoding="utf-8"))["entries"],
                         ["alpha", "beta"])

    def test_empty_picker_without_ready_surface_is_a_presentation_error(self):
        failures = []
        ready = threading.Event()
        server = threading.Thread(target=fake_wayfire, args=(self.socket_path, failures, ready), daemon=True)
        server.start()
        self.assertTrue(ready.wait(2), "fake Wayfire socket did not start")
        with (self.runtime / "scottland" / "wayland-test.env").open("ab") as record:
            record.write(b"PICKER_TEST_SUPPRESS_READY=1\0")
        result = self.run_picker(b"", "--show-empty")
        server.join(timeout=6)

        self.assertFalse(server.is_alive(), "fake Wayfire did not receive the output queries")
        self.assertEqual(failures, [])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"picker surface was not presented", result.stderr)

    def test_explicit_unmatched_compositor_does_not_open_picker_on_another_display(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as live:
            live.bind(str(self.socket_path))
            live.listen(2)
            env = dict(self.env, WAYFIRE_SOCKET=str(self.socket_path.with_name("stale")))
            result = self.run_picker(b"private clipboard entry\n", env=env)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"caller's Wayfire socket", result.stderr)
        self.assertFalse(self.qs_log.exists())

    def test_base_picker_is_called_when_an_old_widget_build_is_active(self):
        widget = self.bin / "scottland-widget"
        widget.unlink()
        widget.write_text("#!/bin/sh\nexit 2\n", encoding="utf-8")
        widget.chmod(0o755)
        hooks = self.root / "installed"
        base = hooks / "tools/base"
        base.mkdir(parents=True)
        picker = base / "scottland-widget"
        picker.write_text('#!/bin/sh\n[ "$1" = select-list ] && cat\n', encoding="utf-8")
        picker.chmod(0o755)
        env = dict(self.env, SCOTTLAND_HOOKS=str(hooks))
        result = self.run_picker(b"base input\n", env=env)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"base input\n", b""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
