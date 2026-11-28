#!/usr/bin/env python3
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "core/emoji/emoji.tsv"
SOURCE = ROOT / "core/emoji/data/emoji-test.txt"
GENERATOR = ROOT / "core/emoji/generate.py"
EMOJI = ROOT / "core/libexec/scottland-emoji"


class EmojiCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.scratch = Path(self.temp.name)
        bin_dir = self.scratch / "bin"
        bin_dir.mkdir()
        widget = Path(os.environ.get(
            "SCOTTLAND_WIDGET_TEST_BIN", ROOT / "build/tools/bin/scottland-widget"
        )).resolve()
        self.assertTrue(widget.is_file(), "build the Rust tools before running this test")
        (bin_dir / "scottland-widget").symlink_to(widget)
        self.env = dict(
            os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}",
            SCOTTLAND_HOOKS=str(ROOT / "core"), EMOJI_TEST_DIR=str(self.scratch),
        )
        commands = {
            "scottland-clipboard": """#!/bin/sh
printf '%s\n' "$*" >> "$EMOJI_TEST_DIR/calls"
case "$1" in
  focused-target)
    [ "${EMOJI_TEST_NO_TARGET:-}" != 1 ] || { echo 'no focused target' >&2; exit 1; }
    echo 42 ;;
  snapshot) echo 9 ;;
  type-text|copy-text) cat > "$EMOJI_TEST_DIR/delivered" ;;
  release) ;;
  *) exit 2 ;;
esac
""",
            "scottland-list-picker": """#!/bin/sh
printf '%s\n' "$*" >> "$EMOJI_TEST_DIR/calls"
cat > "$EMOJI_TEST_DIR/choices"
case "${EMOJI_TEST_PICK:-first}" in
  cancel) exit 1 ;;
  unknown) echo 'not a shipped emoji' ;;
  first) head -n 1 "$EMOJI_TEST_DIR/choices" ;;
esac
""",
        }
        for name, body in commands.items():
            command = bin_dir / name
            command.write_text(body, encoding="utf-8")
            command.chmod(0o755)

    def run_emoji(self, *args, **settings):
        return subprocess.run(
            [EMOJI, *args], capture_output=True, env=dict(self.env, **settings),
            text=True, timeout=8, check=False,
        )

    def calls(self):
        return (self.scratch / "calls").read_text(encoding="utf-8").splitlines()

    def test_insert_delivers_to_captured_target_and_preserves_the_catalogue(self):
        result = self.run_emoji()
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.calls(), [
            "focused-target", "snapshot", "--prompt Choose an emoji",
            "type-text --snapshot 9 --target 42",
        ])
        rows = [line.split("\t", 1) for line in DATA.read_text(encoding="utf-8").splitlines()
                if line and not line.startswith("# ")]
        shown = (self.scratch / "choices").read_text(encoding="utf-8")
        self.assertEqual(shown, "".join(f"{emoji} {name}\n" for emoji, name in rows))
        self.assertEqual((self.scratch / "delivered").read_text(encoding="utf-8"), rows[0][0])

    def test_cancel_releases_snapshot_without_changing_clipboard(self):
        self.assertEqual(self.run_emoji(EMOJI_TEST_PICK="cancel").returncode, 1)
        self.assertEqual(self.calls(), ["focused-target", "snapshot", "--prompt Choose an emoji", "release 9"])
        self.assertFalse((self.scratch / "delivered").exists())

    def test_copy_mode_skips_target_snapshot_and_paste_path(self):
        self.assertEqual(self.run_emoji("--copy").returncode, 0)
        self.assertEqual(self.calls(), ["--prompt Choose an emoji", "copy-text --copy-only"])

    def test_unknown_picker_output_releases_snapshot_and_fails(self):
        result = self.run_emoji(EMOJI_TEST_PICK="unknown")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown emoji", result.stderr)
        self.assertEqual(self.calls()[-1], "release 9")

    def test_no_focused_target_stops_before_snapshot_or_picker(self):
        result = self.run_emoji(EMOJI_TEST_NO_TARGET="1")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.calls(), ["focused-target"])

    def test_offline_generator_recreates_the_shipped_list(self):
        output = self.scratch / "generated.tsv"
        subprocess.run([sys.executable, str(GENERATOR), str(SOURCE), str(output)], check=True)
        self.assertEqual(output.read_bytes(), DATA.read_bytes())


if __name__ == "__main__":
    unittest.main()
