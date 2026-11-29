#!/usr/bin/env python3
"""Clipboard CLI coverage against fixtures for the existing service protocol."""
import contextlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "core/libexec/scottland-clipboard"


def field(data):
    return struct.pack(">I", len(data)) + data


@contextlib.contextmanager
def endpoint(path, byte_order, exchanges):
    errors = []
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        server.listen()
        server.settimeout(4)

        def serve():
            try:
                for expected, reply in exchanges:
                    with server.accept()[0] as peer, peer.makefile("rb") as read:
                        peer.settimeout(4)
                        size = struct.unpack(byte_order + "I", read.read(4))[0]
                        body = read.read(size)
                        if isinstance(expected, dict):
                            assert json.loads(body) == expected, body
                        else:
                            assert body == expected, body
                        peer.sendall(struct.pack(byte_order + "I", len(reply)) + reply)
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=serve)
        thread.start()
        yield
        thread.join(timeout=5)
        if thread.is_alive():
            raise AssertionError("fixture did not receive all requests")
        if errors:
            raise errors[0]


class ClipboardListTests(unittest.TestCase):
    def setUp(self):
        local = tempfile.TemporaryDirectory(prefix="slc-")
        self.addCleanup(local.cleanup)
        self.root = Path(local.name)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        widget = Path(os.environ.get(
            "SCOTTLAND_WIDGET_TEST_BIN", ROOT / "build/tools/bin/scottland-widget"
        )).resolve()
        self.assertTrue(widget.is_file(), "build the Rust tools before running this test")
        (bin_dir / "scottland-widget").symlink_to(widget)
        self.service = self.root / "scottland/clipboard-wayland-test/service.sock"
        self.service.parent.mkdir(parents=True)
        self.wayfire = self.root / "wf.sock"
        picker = bin_dir / "scottland-list-picker"
        picker.write_text("""#!/bin/sh
printf '%s\n' "$*" > "$FIXTURE_DIR/args"
cat > "$FIXTURE_DIR/choices"
if [ -n "${PICKER_LINE:-}" ]; then sed -n "${PICKER_LINE}p" "$FIXTURE_DIR/choices"; fi
if [ -n "${PICKER_REPLY:-}" ]; then printf '%s\n' "$PICKER_REPLY"; fi
if [ -n "${PICKER_ERROR:-}" ]; then printf '%s\n' "$PICKER_ERROR" >&2; fi
exit "${PICKER_STATUS:-1}"
""", encoding="utf-8")
        picker.chmod(0o755)
        self.environment = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}",
                                XDG_RUNTIME_DIR=str(self.root), WAYLAND_DISPLAY="wayland-test",
                                WAYFIRE_SOCKET=str(self.wayfire), FIXTURE_DIR=str(self.root))
        self.environment.pop("SCOTTLAND_HOOKS", None)

    def invoke(self, *args, input=b"", **settings):
        return subprocess.run(
            [SCRIPT, *args], input=input, env=dict(self.environment, **settings),
            capture_output=True, timeout=8, check=False,
        )

    def test_duplicate_and_literal_collision_labels_select_exact_rows(self):
        mime = field(b"text/plain;charset=utf-8")
        rows = [(11, b"same"), (12, b"same"), (13, "same · entry-0:1".encode())]
        reply = b"\x00" + struct.pack(">I", len(rows))
        for index, data in rows:
            reply += struct.pack(">Q", index) + mime + field(data)
        for line, (expected, _) in enumerate(rows, 1):
            with endpoint(self.service, ">", [
                (b"\x02", reply),
                (struct.pack(">BQBQ", 6, expected, 0, 0), b"\x00"),
            ]):
                result = self.invoke("history", PICKER_LINE=str(line), PICKER_STATUS="0")
            self.assertEqual((result.returncode, result.stderr), (0, b""))
            labels = (self.root / "choices").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(set(labels)), len(rows))
            self.service.unlink()

    def test_empty_history_is_a_cancel(self):
        with endpoint(self.service, ">", [(b"\x02", b"\x00" + struct.pack(">I", 0))]):
            result = self.invoke("history")
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"selection cancelled", result.stderr)

    def test_clear_dismissal_can_print_a_runtime_warning(self):
        with endpoint(self.service, ">", [(b"\x03", b"\x00")]):
            result = self.invoke("clear", PICKER_ERROR="runtime warning")
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual((self.root / "args").read_text(), "--show-empty --prompt Clipboard history\n")
        self.assertEqual((self.root / "choices").read_bytes(), b"")

    def test_rejected_clear_does_not_open_picker(self):
        with endpoint(self.service, ">", [(b"\x03", b"\x01clear rejected")]):
            result = self.invoke("clear")
        self.assertIn(b"clear rejected", result.stderr)
        self.assertFalse((self.root / "args").exists())

    def test_clear_presentation_failure_reports_history_was_cleared(self):
        for settings in [
            {"PICKER_STATUS": "2", "PICKER_ERROR": "picker surface failed"},
            {"PICKER_STATUS": "0"},
            {"PICKER_REPLY": "unexpected selection"},
        ]:
            with self.subTest(settings=settings):
                with endpoint(self.service, ">", [(b"\x03", b"\x00")]):
                    result = self.invoke("clear", **settings)
                self.assertEqual(result.returncode, 1)
                self.assertIn(b"history was cleared but the empty history view could not be presented", result.stderr)
                self.service.unlink()

    def test_copy_file_preserves_option_like_filename_after_marker(self):
        file = self.root / "--help"
        file.write_bytes(b"payload")
        request = struct.pack(">BBQ", 5, 1, 0) + field(b"text/plain") + field(b"payload")
        with endpoint(self.service, ">", [(request, b"\x00")]):
            result = subprocess.run(
                [SCRIPT, "copy-file", "--copy-only", "--", "--help", "text/plain"],
                cwd=self.root, env=self.environment, capture_output=True, timeout=8, check=False,
            )
        self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_snapshot_returns_a_session_token(self):
        with endpoint(self.service, ">", [(b"\x07", struct.pack(">BQ", 0, 23))]):
            result = self.invoke("snapshot")
        self.assertEqual((result.returncode, result.stdout), (0, b"23\n"))

    def test_type_text_checks_focus_and_sends_the_expected_request(self):
        text = "🌱".encode("utf-8")
        focus = {"method": "scottland/desktop-model", "data": {"slice": "desktop"}}
        reply = b'{"windows":[{"id":42,"focused":true}]}'
        request = struct.pack(">BQQ", 9, 42, 23) + field(text)
        with endpoint(self.wayfire, "<", [(focus, reply)]), endpoint(self.service, ">", [(request, b"\x00")]):
            result = self.invoke("type-text", "--target", "42", "--snapshot", "23", input=text)
        self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_type_text_rejects_non_utf8_before_service_mutation(self):
        focus = {"method": "scottland/desktop-model", "data": {"slice": "desktop"}}
        with endpoint(self.wayfire, "<", [(focus, b'{"windows":[{"id":42,"focused":true}]}')]):
            result = self.invoke("type-text", "--target", "42", "--snapshot", "23", input=b"\xff")
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"not valid UTF-8", result.stderr)


if __name__ == "__main__":
    unittest.main()
