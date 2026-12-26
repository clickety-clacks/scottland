#!/usr/bin/env python3
"""Theme-memory behavior with temporary state and a stand-in theme command.

File publications stand in for Omarchy theme selection; no compositor, user
configuration, installed theme setter or timer is exercised by these fixtures.
"""
from contextlib import redirect_stderr
import io
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1]/"omarchy/libexec/scottland-omarchy-solar-theme"


class ThemeMemory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="theme-memory-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = patch.dict(os.environ, {
            "HOME": str(self.root), "XDG_STATE_HOME": str(self.root/"state"),
            "XDG_CONFIG_HOME": str(self.root/"config"), "SCOTTLAND_SOLAR_OPT_IN": "1",
            "SCOTTLAND_SOLAR_FILE": str(self.root/"solar.ini"),
            "SCOTTLAND_SOLAR_TRANSITION_FILE": str(self.root/"state/scottland/solar-transition.json"),
            "SCOTTLAND_OMARCHY_SOLAR_FILE": str(self.root/"themes.ini"),
            "OMARCHY_PATH": str(self.root/"omarchy"),
        })
        env.start()
        self.addCleanup(env.stop)
        self.adapter = self.load()
        self.adapter.solar_file.write_text("[solar]\nenabled=true\n")
        self.calls = []
        self.publish("initial-dark")
        self.event("dark", "initial", acknowledged=True)
        self.assertEqual(self.adapter.run_once(), "unchanged")

    def load(self):
        loader = SourceFileLoader("theme_memory_fixture", str(SOURCE))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        return module

    def publish(self, name):
        (self.root/".config/omarchy/themes"/name).mkdir(parents=True, exist_ok=True)
        path = self.adapter.current_theme_file
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".next")
        temporary.write_text(name+"\n")
        temporary.replace(path)

    def event(self, mode, identity, acknowledged=False):
        self.adapter._atomic_write({"schema": 1, "enabled": True, "mode": mode,
                                    "transition_id": identity,
                                    "consumer_ack": identity if acknowledged else None})

    def memory(self):
        return json.loads(self.adapter.memory_file.read_text())

    def setter(self, argv, **kwargs):
        self.assertEqual(argv[:3], ["omarchy", "theme", "set"])
        self.calls.append(argv[3])
        self.publish(argv[3].lower().replace(" ", "-"))
        return subprocess.CompletedProcess(argv, 0)

    def run_once(self):
        with patch.object(self.adapter.subprocess, "run", side_effect=self.setter):
            return self.adapter.run_once()

    def test_independent_memories_restore_dark_light_dark_once(self):
        self.publish("personal-dark")
        self.assertEqual(self.run_once(), "unchanged")
        self.event("light", "sunrise")
        self.assertEqual(self.run_once(), "watercolor-dream-light")
        self.publish("personal-light")
        self.assertEqual(self.run_once(), "unchanged")
        self.event("dark", "sunset")
        self.assertEqual(self.run_once(), "personal-dark")
        self.assertEqual(self.run_once(), "unchanged")
        self.event("light", "next-sunrise")
        self.assertEqual(self.run_once(), "personal-light")
        self.assertEqual(self.calls, ["watercolor-dream-light", "personal-dark", "personal-light"])
        self.assertEqual(self.memory()["choices"], {"dark": "personal-dark", "light": "personal-light"})

    def test_restart_and_polls_preserve_manual_choice(self):
        self.publish("personal-dark")
        self.run_once()
        self.adapter = self.load()
        for _ in range(3):
            self.assertEqual(self.run_once(), "unchanged")
        self.assertEqual(self.adapter.current_theme_file.read_text(), "personal-dark\n")
        self.assertEqual(self.memory()["choices"], {"dark": "personal-dark"})
        self.assertEqual(self.calls, [])

    def test_disabled_missing_and_unset_config_do_not_observe_or_apply(self):
        before = self.adapter.memory_file.read_bytes()
        self.publish("while-disabled")
        self.event("light", "sunrise")
        for config in (None, "[solar]\n", "[solar]\nenabled=false\n"):
            if config is None:
                self.adapter.solar_file.unlink(missing_ok=True)
            else:
                self.adapter.solar_file.write_text(config)
            self.assertEqual(self.run_once(), "off")
            self.assertEqual(self.adapter.memory_file.read_bytes(), before)
        self.assertEqual(self.calls, [])

    def test_corrupt_memory_refuses_without_theme_or_ack(self):
        self.adapter.memory_file.write_text('{"schema": 99}')
        self.event("light", "sunrise")
        with self.assertRaises(ValueError):
            self.run_once()
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.adapter.read_transition()["consumer_ack"])

    def test_watch_recovers_when_invalid_mapping_is_saved(self):
        self.event("light", "sunrise")
        mapping = self.adapter.config_file
        mapping.write_text("broken mapping")
        setter = self.root / "omarchy-bin" / "omarchy"
        setter.parent.mkdir()
        setter.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >> "$HOME/commands"\n')
        setter.chmod(0o755)
        commands = self.root / "commands"
        log = self.root / "watch.log"

        def wait_until(predicate):
            deadline = time.monotonic() + 5
            while not predicate():
                self.assertIsNone(process.poll(), log.read_text())
                self.assertLess(time.monotonic(), deadline, log.read_text())
                time.sleep(0.02)

        with log.open("w") as output:
            process = subprocess.Popen([str(SOURCE)], stderr=output,
                                       env={**os.environ, "PATH": f"{setter.parent}:{os.environ['PATH']}"})
            try:
                wait_until(lambda: "waiting for a save" in log.read_text())
                self.assertFalse(commands.exists())
                corrected = mapping.with_suffix(".new")
                corrected.write_text("[themes]\nday=Morning\nnight=Evening\n")
                corrected.replace(mapping)
                wait_until(lambda: self.adapter.read_transition()["consumer_ack"] == "sunrise")
                self.event("dark", "sunset")
                wait_until(lambda: self.adapter.read_transition()["consumer_ack"] == "sunset")
                self.assertEqual(commands.read_text().splitlines(),
                                 ["theme", "set", "Morning", "theme", "set", "Evening"])
                self.assertEqual(log.read_text().count("waiting for a save"), 1)
            finally:
                process.terminate()
                process.wait(timeout=5)

    def test_watch_reports_read_failure_and_resumes_after_backoff(self):
        self.event("light", "sunrise")
        self.adapter.config_file.write_text("broken mapping")

        def correct_mapping(delay):
            self.assertEqual(delay, 300)
            self.assertEqual(self.calls, [])
            self.adapter.config_file.write_text("[themes]\nday=Morning\n")

        class Recovered(Exception):
            pass

        errors = io.StringIO()
        with redirect_stderr(errors), \
             patch.object(self.adapter, "wait_for_transition_change",
                          side_effect=[OSError("fixture read error"), Recovered()]), \
             patch.object(self.adapter.time, "sleep", side_effect=correct_mapping) as sleep, \
             patch.object(self.adapter.subprocess, "run", side_effect=self.setter):
            with self.assertRaises(Recovered):
                self.adapter.watch()
        sleep.assert_called_once_with(300)
        self.assertIn("waiting for a save", errors.getvalue())
        self.assertIn("watcher failed: fixture read error; retrying in five minutes", errors.getvalue())
        self.assertEqual(self.calls, ["Morning"])
        self.assertEqual(self.adapter.read_transition()["consumer_ack"], "sunrise")

    def test_watch_retries_failed_theme_command(self):
        self.event("light", "sunrise")
        attempts = []

        def setter(argv, **kwargs):
            attempts.append(argv)
            if len(attempts) == 1:
                raise subprocess.CalledProcessError(1, argv)
            return self.setter(argv, **kwargs)

        class Applied(Exception):
            pass

        with patch.object(self.adapter.subprocess, "run", side_effect=setter), \
             patch.object(self.adapter.time, "sleep") as sleep, \
             patch.object(self.adapter, "wait_for_transition_change", side_effect=Applied):
            with self.assertRaises(Applied):
                self.adapter.watch()
        sleep.assert_called_once_with(300)
        self.assertEqual(attempts, [["omarchy", "theme", "set", "watercolor-dream-light"]] * 2)
        self.assertEqual(self.adapter.read_transition()["consumer_ack"], "sunrise")

    def image(self, relative):
        path = self.root/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        # Fixtures exercise publications and command ordering, not decoding.
        path.write_bytes(b"fixture image")
        return path

    def background(self, path):
        link = self.adapter.current_wallpaper_file
        link.parent.mkdir(parents=True, exist_ok=True)
        temporary = link.with_name("background.next")
        temporary.symlink_to(path)
        temporary.replace(link)

    def appearance_setter(self, argv, **kwargs):
        if argv[:3] == ["omarchy", "theme", "set"]:
            result = self.setter(argv, **kwargs)
            # Even a same-theme set replaces the selected wallpaper.
            self.background(self.image("defaults/"+argv[3]+".png"))
            return result
        self.assertEqual(argv[:4], ["omarchy", "theme", "bg", "set"])
        self.calls.append(("wallpaper", argv[4]))
        self.background(Path(argv[4]))
        return subprocess.CompletedProcess(argv, 0)

    def appearance_once(self):
        with patch.object(self.adapter.subprocess, "run", side_effect=self.appearance_setter):
            return self.adapter.run_once()

    def wallpaper_pair(self, same_theme=False):
        dark = self.image("dark pictures/shared name.png")
        light = self.image("light pictures/shared name.png")
        self.publish("shared" if same_theme else "personal-dark")
        self.background(dark)
        self.appearance_once()
        self.event("light", "sunrise")
        self.appearance_once()
        self.publish("shared" if same_theme else "personal-light")
        self.background(light)
        self.appearance_once()
        return dark, light

    def test_same_theme_distinct_same_basename_wallpapers_round_trip(self):
        dark, light = self.wallpaper_pair(same_theme=True)
        self.calls.clear()
        for mode, photo in (("dark", dark), ("light", light)):
            self.event(mode, "return-"+mode)
            self.assertEqual(self.appearance_once(), "shared")
            self.assertEqual(self.adapter.current_wallpaper_file.resolve(), photo)
            self.adapter = self.load()
            self.assertEqual(self.appearance_once(), "unchanged")
        self.assertEqual(self.calls, ["shared", ("wallpaper", str(dark)),
                                     "shared", ("wallpaper", str(light))])

    def test_old_theme_only_state_and_first_wallpaper_observation(self):
        old = self.memory()
        old.pop("wallpapers", None)
        old["choices"]["dark"] = "personal-dark"
        self.adapter._atomic_write(old, self.adapter.memory_file)
        photo = self.image("Pictures/first.png")
        self.background(photo)
        self.adapter = self.load()
        self.appearance_once()
        self.assertEqual(self.memory()["choices"], {"dark": "personal-dark"})
        self.assertEqual(self.memory()["wallpapers"], {"dark": {"path": str(photo)}})
        self.assertEqual(self.calls, [])

    def test_interrupted_automatic_publication_is_not_manual_on_restart(self):
        dark, light = self.wallpaper_pair()
        self.event("dark", "sunset")
        def interrupted(argv, **kwargs):
            self.appearance_setter(argv, **kwargs)
            raise KeyboardInterrupt()
        with patch.object(self.adapter.subprocess, "run", side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.adapter.run_once()
        self.adapter = self.load()
        self.appearance_once()
        self.assertEqual(self.memory()["wallpapers"],
                         {"dark": {"path": str(dark)}, "light": {"path": str(light)}})

    def test_wallpaper_setter_failure_is_not_acknowledged_as_success(self):
        dark, light = self.wallpaper_pair()
        self.event("dark", "sunset")
        def fail(argv, **kwargs):
            result = self.appearance_setter(argv, **kwargs)
            if argv[:4] == ["omarchy", "theme", "bg", "set"]:
                raise subprocess.CalledProcessError(7, argv)
            return result
        with patch.object(self.adapter.subprocess, "run", side_effect=fail):
            with self.assertRaises(subprocess.CalledProcessError):
                self.adapter.run_once()
        self.assertIsNone(self.adapter.read_transition()["consumer_ack"])
        manual = self.image("Pictures/after-failure.png")
        self.background(manual)
        self.adapter = self.load()
        self.appearance_once()
        self.assertEqual(self.memory()["wallpapers"],
                         {"dark": {"path": str(manual)}, "light": {"path": str(light)}})

if __name__ == "__main__":
    unittest.main(verbosity=2)
