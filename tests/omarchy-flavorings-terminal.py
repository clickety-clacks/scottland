#!/usr/bin/env python3
"""Guest-side terminal for the Flavorings step of omarchy-installed-gui.py.

Runs inside a fullscreen foot window. A real key press reads the installed
theme CLI; a real left click (terminal mouse report) reads the installed
session defaults. The receipt is written only after both inputs arrive.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import termios
import time
import tty

work = Path(sys.argv[1])
receipt = {}
fd = sys.stdin.fileno()
original = termios.tcgetattr(fd)
try:
    tty.setraw(fd)
    print("\033[2J\033[HGooarchy Flavorings\r\nPress T to read the current theme.", flush=True)
    (work / "keyboard-ready").touch()
    while os.read(fd, 1).lower() != b"t":
        pass
    receipt["key_ns"] = time.time_ns()
    receipt["theme"] = subprocess.check_output(["/usr/bin/gooarchy-theme"], text=True).strip()
    if not re.fullmatch(r"(light|dark) \(Sunlight schedule: (on|off)\)", receipt["theme"]):
        raise RuntimeError(receipt["theme"])
    print("\r\n" + receipt["theme"] + "\r\nClick to inspect the installed session defaults.\r\n"
          "\033[?1000h\033[?1006h", end="", flush=True)
    (work / "pointer-ready").touch()
    buffer = b""
    while True:
        buffer = (buffer + os.read(fd, 64))[-512:]
        click = re.search(rb"\x1b\[<0;(\d+);(\d+)M", buffer)
        if click:
            receipt["left_click_cell"] = list(map(int, click.groups()))
            receipt["click_ns"] = time.time_ns()
            break
    result = subprocess.check_output(["/usr/bin/gooarchy-flavorings-apply", "--list"], text=True)
    if "color-scheme: Omarchy's own" not in result.splitlines():
        raise RuntimeError(result)
    receipt["defaults"] = result.splitlines()
    print("\r\n" + result.replace("\n", "\r\n"), flush=True)
    pending = work / "inputs.pending"
    pending.write_text(json.dumps(receipt))
    pending.replace(work / "inputs.json")
except Exception as err:
    (work / "terminal-error.txt").write_text(str(err))
    raise
finally:
    print("\033[?1000l\033[?1006l", end="", flush=True)
    termios.tcsetattr(fd, termios.TCSANOW, original)
# Keep the window on screen for the final screenshot.
time.sleep(45)
