#!/usr/bin/env python3
"""Exercise visible setup consent and command sequencing with isolated command stand-ins.

This does not exercise Quickshell, sudo authentication or a real package transaction.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]


class InstallEntryTests(unittest.TestCase):
    def run_guide(self, answers, failure="", readback='[{"id":"scottland.install","enabled":false}]',
                  readback_status=0, architecture="x86_64",
                  omarchy_package="omarchy 4.5.0-2", stock_status=0):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            commands = root / "commands"
            commands.mkdir()
            log = root / "commands.log"
            # The archive installer has its own VM proof. Observe the local handoff
            # without duplicating its package list or exercising system package tools.
            (root / "install").mkdir()
            guide = root / "install/setup.sh"
            guide.write_bytes((REPO / "omarchy/install/setup.sh").read_bytes())
            (root / "compat.json").write_bytes((REPO / "omarchy/compat.json").read_bytes())
            (root / "install/stock-4.5.sh").write_text(
                '#!/bin/bash\nprintf "stock-4.5 handoff\\n" >>"$COMMAND_LOG"\n'
                'exit "$STOCK_STATUS"\n')
            for command in ("omarchy", "curl", "gpg", "sudo", "sudoedit", "pacman",
                            "scottland-omarchy-setup", "uname"):
                path = commands / command
                path.write_text('''#!/bin/bash
name=${0##*/}
printf '%s' "$name" >>"$COMMAND_LOG"
for arg in "$@"; do printf ' %s' "$arg" >>"$COMMAND_LOG"; done
printf '\\n' >>"$COMMAND_LOG"
case "$name $*" in
  "$FAIL_COMMAND") exit 1 ;;
esac
if [[ $name == uname ]]; then echo "$TEST_ARCHITECTURE"; fi
if [[ $name == pacman && $* == '-Q omarchy' ]]; then echo "$OMARCHY_PACKAGE"; fi
if [[ $name == gpg ]]; then echo 'Fingerprint displayed by gpg'; fi
if [[ $name == omarchy && $* == 'plugin list --json' ]]; then
  echo "$PLUGIN_READBACK"
  exit "$READBACK_STATUS"
fi
''')
                path.chmod(0o755)
            result = subprocess.run(
                ["bash", str(guide)], input=answers,
                text=True, capture_output=True, timeout=10,
                env=dict(os.environ, PATH=f"{commands}:/usr/bin:/bin", HOME=temp,
                         TMPDIR=temp, COMMAND_LOG=str(log), FAIL_COMMAND=failure, PLUGIN_READBACK=readback,
                         READBACK_STATUS=str(readback_status), TEST_ARCHITECTURE=architecture,
                         OMARCHY_PACKAGE=omarchy_package, STOCK_STATUS=str(stock_status)))
            return result, log.read_text().splitlines(), list(root.glob("tmp.*"))

    def test_cancel_before_download(self):
        for package in ("omarchy 4.5.0-2", "omarchy 4.6.1-1"):
            with self.subTest(package=package):
                result, calls, leftovers = self.run_guide("n\n\n", omarchy_package=package)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(calls, ["omarchy plugin disable scottland.install", "uname -m",
                                         "pacman -Q omarchy"])
                self.assertIn("Scottland signed package setup", result.stdout)
                self.assertFalse(leftovers)

    def test_exact_stock_baseline_hands_off_after_consent(self):
        result, calls, leftovers = self.run_guide("y\n\n", omarchy_package="omarchy 4.5.0-3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["omarchy plugin disable scottland.install", "uname -m",
                                 "pacman -Q omarchy", "stock-4.5 handoff"])
        self.assertIn("without a full system", result.stdout)
        self.assertFalse(leftovers)

    def test_exact_stock_baseline_can_decline_before_handoff(self):
        result, calls, leftovers = self.run_guide("n\n\n", omarchy_package="omarchy 4.5.0-3")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(calls, ["omarchy plugin disable scottland.install", "uname -m",
                                 "pacman -Q omarchy"])
        self.assertFalse(leftovers)

    def test_stock_handoff_failure_remains_visible(self):
        result, calls, leftovers = self.run_guide("y\n\n", omarchy_package="omarchy 4.5.0-3",
                                                 stock_status=1)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls[-1], "stock-4.5 handoff")
        self.assertIn("Scottland setup stopped", result.stdout)
        self.assertFalse(leftovers)

    def test_arm_redirects_before_signed_package_setup(self):
        result, calls, leftovers = self.run_guide("\n", architecture="aarch64")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["omarchy plugin disable scottland.install", "uname -m"])
        self.assertIn("Your architecture is aarch64", result.stdout)
        self.assertIn("https://github.com/clickety-clacks/scottland#install-and-upgrade-on-omarchy",
                      result.stdout)
        self.assertNotIn("Scottland signed package setup", result.stdout)
        self.assertFalse(leftovers)

    def test_unsupported_omarchy_version_stops_before_trust(self):
        for package in ("omarchy 4.0.2-2", "omarchy 4.7.0-1", ""):
            with self.subTest(package=package):
                result, calls, leftovers = self.run_guide("\n", omarchy_package=package)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, ["omarchy plugin disable scottland.install",
                                         "uname -m", "pacman -Q omarchy"])
                self.assertIn("Supported: Omarchy 4.5 and 4.6 on x86_64", result.stdout)
                self.assertFalse(leftovers)

    def test_failed_disable_with_committed_readback_reaches_consent(self):
        result, calls, leftovers = self.run_guide("y\nno\n\n",
            "omarchy plugin disable scottland.install")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[:2], ["omarchy plugin disable scottland.install",
                                    "omarchy plugin list --json"])
        self.assertIn("Scottland signed package setup", result.stdout)
        self.assertIn("Signing key was not enrolled", result.stdout)
        self.assertFalse(any(c.startswith("sudo ") for c in calls))
        self.assertFalse(leftovers)

    def test_failed_disable_with_enabled_or_missing_readback_stops(self):
        for readback in ('[{"id":"scottland.install","enabled":true}]', '[]'):
            with self.subTest(readback=readback):
                result, calls, leftovers = self.run_guide("\n",
                    "omarchy plugin disable scottland.install", readback)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, ["omarchy plugin disable scottland.install",
                                        "omarchy plugin list --json"])
                self.assertIn("Could not confirm", result.stderr)
                self.assertNotIn("Scottland signed package setup", result.stdout)
                self.assertFalse(leftovers)

    def test_failed_disable_and_failed_readback_stops(self):
        result, calls, leftovers = self.run_guide("\n",
            "omarchy plugin disable scottland.install", readback_status=1)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["omarchy plugin disable scottland.install",
                                "omarchy plugin list --json"])
        self.assertIn("Could not confirm", result.stderr)
        self.assertNotIn("Scottland signed package setup", result.stdout)
        self.assertFalse(leftovers)

    def test_no_trust_without_fingerprint_confirmation(self):
        result, calls, leftovers = self.run_guide("y\nno\n\n")
        self.assertEqual(result.returncode, 0)
        self.assertFalse(any(c.startswith("sudo ") for c in calls))
        self.assertIn("Signing key was not enrolled", result.stdout)
        self.assertIn("F56B 5368 815D 6C60 7C41 265A 69FC C98C 28CD 08EC", result.stdout)
        self.assertFalse(leftovers)

    def test_success_preserves_prompts_and_separate_switch(self):
        result, calls, leftovers = self.run_guide("y\nyes\ny\ny\n\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(next(i for i, c in enumerate(calls) if c.startswith("gpg ")),
                        next(i for i, c in enumerate(calls) if c.startswith("sudo pacman-key --add")))
        self.assertEqual(calls[-5:], ["sudoedit /etc/pacman.conf", "omarchy update",
            "sudo pacman -S scottland scottland-omarchy gooarchy-flavorings",
            "pacman -Q scottland scottland-omarchy gooarchy-flavorings",
            "scottland-omarchy-setup"])
        self.assertIn("Switching closes", result.stdout)
        self.assertFalse(leftovers)

    def test_failed_update_stops_before_install(self):
        result, calls, leftovers = self.run_guide("y\nyes\ny\ny\n\n", "omarchy update")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls[-1], "omarchy update")
        self.assertIn("do not skip it", result.stdout)
        self.assertNotIn("Setup finished", result.stdout)
        self.assertFalse(leftovers)

    def test_failed_key_enrollment_stops_with_retry_message(self):
        result, calls, leftovers = self.run_guide("y\nyes\n\n",
            "sudo pacman-key --lsign-key F56B5368815D6C607C41265A69FCC98C28CD08EC")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(calls[-1].startswith("sudo pacman-key --lsign-key"))
        self.assertIn("setup stopped", result.stdout)
        self.assertFalse(leftovers)


if __name__ == "__main__":
    unittest.main(verbosity=2)
