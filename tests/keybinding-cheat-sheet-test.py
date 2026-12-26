#!/usr/bin/env python3
"""Behavior checks for the shortcut-sheet command around its session IPC boundary."""

import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMMAND = ROOT / "core/libexec/scottland-keybindings"


def receive_exact(connection, size):
    data = bytearray()
    while len(data) < size:
        chunk = connection.recv(size - len(data))
        if not chunk:
            raise ConnectionError("client closed an incomplete IPC request")
        data.extend(chunk)
    return bytes(data)


class IpcSession:
    def __init__(self, runtime, windows, request_count, run_reply=None):
        self.path = runtime / "wayfire.sock"
        self.windows = windows
        self.request_count = request_count
        self.run_reply = run_reply or {"result": "ok"}
        self.requests = []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(self.path))
        self.server.listen()
        self.server.settimeout(0.1)
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        deadline = time.monotonic() + 5
        while len(self.requests) < self.request_count and time.monotonic() < deadline:
            try:
                connection, _ = self.server.accept()
            except socket.timeout:
                continue
            with connection:
                size = struct.unpack("<I", receive_exact(connection, 4))[0]
                request = json.loads(receive_exact(connection, size))
                self.requests.append(request)
                if request.get("method") == "scottland/desktop-model":
                    reply = {"windows": self.windows}
                elif request.get("method") == "scottland/run-binding":
                    reply = self.run_reply
                else:
                    reply = {"error": "unexpected method"}
                payload = json.dumps(reply).encode("utf-8")
                connection.sendall(struct.pack("<I", len(payload)) + payload)

    def finish(self):
        self.thread.join(timeout=5)
        self.server.close()
        if self.thread.is_alive():
            raise AssertionError("session IPC did not receive its expected requests")


class ShortcutSheetBehavior(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="scottland-keybindings-")
        self.root = Path(self.tmp.name)
        self.runtime = self.root / "runtime"
        self.session_dir = self.runtime / "scottland"
        self.session_dir.mkdir(parents=True)
        self.picker = self.root / "scottland-list-picker"
        self.picker.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            "from pathlib import Path\n"
            "mode = os.environ.get('PICKER_MODE')\n"
            "if mode == 'early': print(os.environ['PICKER_SELECTION']); sys.exit(0)\n"
            "if mode == 'fail': sys.stderr.write('picker surface failed\\n'); sys.exit(5)\n"
            "payload = sys.stdin.read()\n"
            "capture = os.environ.get('PICKER_CAPTURE')\n"
            "if capture: Path(capture).write_text(payload)\n"
            "selection = os.environ.get('PICKER_SELECTION', '')\n"
            "if selection not in payload.splitlines(): sys.exit(4)\n"
            "print(selection)\n"
        )
        self.picker.chmod(0o755)
        widget = Path(os.environ.get(
            "SCOTTLAND_WIDGET_TEST_BIN",
            COMMAND.parents[2] / "build/tools/bin/scottland-widget",
        )).resolve()
        self.assertTrue(widget.is_file(), "build the Rust tools before running this test")
        (self.root / "scottland-widget").symlink_to(widget)

    def tearDown(self):
        self.tmp.cleanup()

    def config(self, text):
        (self.session_dir / "wayfire.ini").write_text(text, encoding="utf-8")

    def env(self, selection=None, capture=None, extra=None):
        environment = os.environ.copy()
        environment["XDG_RUNTIME_DIR"] = str(self.runtime)
        environment["PATH"] = str(self.root) + os.pathsep + environment.get("PATH", "")
        if selection is not None:
            environment["PICKER_SELECTION"] = selection
        if capture is not None:
            environment["PICKER_CAPTURE"] = str(capture)
        if extra:
            environment.update(extra)
        return environment

    def execute(self, args=(), selection=None, capture=None, server=None, extra=None, timeout=8):
        environment = self.env(selection=selection, capture=capture, extra=extra)
        if server:
            environment["WAYFIRE_SOCKET"] = str(server.path)
        result = subprocess.run(
            [str(COMMAND), *args], capture_output=True, text=True,
            env=environment, timeout=timeout, check=False,
        )
        if server:
            server.finish()
        return result

    def test_print_reflects_live_override_labels_and_alternate_chords(self):
        self.config(
            "[command]\n"
            "binding_terminal = <super> KEY_ENTER\n"
            "command_terminal = foot\n"
            "binding_terminal = <super> KEY_T\n"
            "[core]\n"
            "close_top_view = <super> KEY_Q | <alt> KEY_F4\n"
        )

        result = self.execute(args=("--print",))

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            result.stdout.splitlines(),
            ["Super + T → Open terminal", "Super + Q / Alt + F4 → Close focused window"],
        )

    def test_shipped_shortcuts_have_plain_labels(self):
        base_config = (ROOT / "core/config/scottland.ini").read_text(encoding="utf-8")
        self.config(base_config)

        result = self.execute(args=("--print",))
        lines = result.stdout.splitlines()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Super + Enter → Open terminal", lines)
        self.assertIn("Super + comma → Open Scottland Settings", lines)
        self.assertTrue(lines)
        self.assertFalse(any("binding_" in line or "KEY_" in line for line in lines), lines)

    def test_imported_shortcut_uses_its_command_as_label_and_remains_a_binding(self):
        command = "wpctl set-volume -l 1.5 @DEFAULT_AUDIO_SINK@ 5%+"
        self.config(
            "[scottland]\n"
            "shortcut_keys_omarchy_1 = KEY_VOLUMEUP\n"
            f"shortcut_command_omarchy_1 = {command}\n"
        )
        server = IpcSession(self.runtime, [], 2)

        result = self.execute(
            selection=f"Volume up → {command}", server=server,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([request["method"] for request in server.requests],
                         ["scottland/desktop-model", "scottland/run-binding"])
        self.assertEqual(server.requests[1]["data"],
                         {"key": "XF86AudioRaiseVolume", "mods": ""})

    def test_runnable_binding_uses_the_window_focused_before_picker(self):
        self.config("[wm-actions]\ntoggle_fullscreen = <super> KEY_F\n")
        server = IpcSession(self.runtime, [{"id": 42, "focused": True}], 2)

        result = self.execute(selection="Super + F → Toggle fullscreen", server=server)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([request["method"] for request in server.requests],
                         ["scottland/desktop-model", "scottland/run-binding"])
        self.assertEqual(server.requests[1]["data"], {"key": "F", "mods": "SUPER", "target": 42})

    def test_lost_target_returns_one_reason_without_retrying_action(self):
        self.config("[wm-actions]\ntoggle_fullscreen = <super> KEY_F\n")
        server = IpcSession(
            self.runtime, [{"id": 42, "focused": True}], 2,
            run_reply={"error": "this shortcut's target window is no longer focused"},
        )

        result = self.execute(selection="Super + F → Toggle fullscreen", server=server)

        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr,
                         "scottland-keybindings: this shortcut's target window is no longer focused\n")
        self.assertEqual(len(server.requests), 2)

    def test_configured_command_runs_without_a_focused_window(self):
        marker = self.root / "command-ran"
        action = self.root / "record-action"
        action.write_text(
            "#!/usr/bin/env python3\n"
            "import os\n"
            "from pathlib import Path\n"
            "Path(os.environ['COMMAND_MARKER']).write_text('ran')\n"
        )
        action.chmod(0o755)
        self.config(
            "[command]\n"
            "binding_terminal = <super> KEY_ENTER\n"
            f"command_terminal = {action}\n"
        )
        server = IpcSession(self.runtime, [], 1)

        result = self.execute(
            selection="Super + Enter → Open terminal", server=server,
            extra={"COMMAND_MARKER": str(marker)},
        )
        deadline = time.monotonic() + 2
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists(), "configured command did not run")
        self.assertEqual([request["method"] for request in server.requests], ["scottland/desktop-model"])

    def test_pointer_chord_closes_without_invoking_binding(self):
        self.config("[core]\nclose_top_view = <super> BTN_LEFT\n")
        server = IpcSession(self.runtime, [], 1)

        result = self.execute(selection="Super + Left mouse button → Close focused window", server=server)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([request["method"] for request in server.requests], ["scottland/desktop-model"])

    def session(self, windows, request_count):
        (self.runtime / "wayfire.sock").unlink(missing_ok=True)
        return IpcSession(self.runtime, windows, request_count)

    def test_picker_comes_from_path_then_hooks_and_a_missing_one_is_named(self):
        self.config("[core]\nclose_top_view = <super> BTN_LEFT\n")
        hooks = self.root / "hooks"
        (hooks / "libexec").mkdir(parents=True)
        fallback = hooks / "libexec/scottland-list-picker"
        fallback.write_text(self.picker.read_text().replace(
            "import os, sys\n",
            "import os, sys\nopen(os.environ['ORIGIN'], 'w').write('hooks')\n", 1))
        fallback.chmod(0o755)
        tools = self.root / "tools"
        tools.mkdir()
        for name in ["sh", "python3"]:
            (tools / name).symlink_to(shutil.which(name))
        origin = self.root / "origin"
        extra = {"PATH": f"{self.root}:{tools}", "SCOTTLAND_HOOKS": str(hooks), "ORIGIN": str(origin)}
        selection = "Super + Left mouse button → Close focused window"
        for expected in [False, True]:
            with self.subTest(hooks=expected):
                server = self.session([], 1)
                result = self.execute(selection=selection, server=server, extra=extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(origin.exists(), expected)
                self.picker.chmod(0o644)
        fallback.unlink()
        result = self.execute(selection=selection, extra=extra)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (2, "", "scottland-keybindings: scottland-list-picker is not installed\n"))

    def test_long_sheet_reaches_picker_whole_and_picker_status_passes_through(self):
        commands = "".join(
            f"shortcut_keys_omarchy_{index} = <super> KEY_F{1 + index % 12}\n"
            f"shortcut_command_omarchy_{index} = notify-send shortcut-{index:04d}-{'x' * 30}\n"
            for index in range(2000))
        self.config("[scottland]\n" + commands)
        printed = self.execute(args=("--print",))
        self.assertEqual(printed.returncode, 0, printed.stderr)
        self.assertGreater(len(printed.stdout.encode()), 1 << 17)
        capture = self.root / "picker-input"
        lines = printed.stdout.splitlines()
        server = self.session([], 1)
        result = self.execute(selection="not a listed shortcut", capture=capture, server=server)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (4, "", ""))
        self.assertEqual(capture.read_text(), printed.stdout)
        server = self.session([], 1)
        result = self.execute(selection=lines[1234], server=server, extra={"PICKER_MODE": "early"})
        self.assertEqual(result.returncode, 2)
        self.assertIn("Broken pipe", result.stderr)
        server = self.session([], 1)
        result = self.execute(server=server, extra={"PICKER_MODE": "fail"})
        self.assertEqual((result.returncode, result.stderr), (5, "picker surface failed\n"))

    def test_bad_config_fails_before_picker_receives_partial_list(self):
        self.config("[command]\nbinding_terminal = <super> KEY_ENTER\nmalformed line\n")
        capture = self.root / "picker-input"

        result = self.execute(capture=capture)

        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(len(result.stderr.splitlines()), 1)
        self.assertIn("malformed line", result.stderr)
        self.assertFalse(capture.exists(), "picker opened before full configuration parsing completed")


if __name__ == "__main__":
    unittest.main()
