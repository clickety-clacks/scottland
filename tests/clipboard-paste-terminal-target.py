#!/usr/bin/env python3
"""Save bytes received by the focused terminal."""

from pathlib import Path
import os
import sys
import tty


ready_path, result_path = map(Path, sys.argv[1:3])
if sys.argv[3:] == ["--raw"]:
    tty.setraw(sys.stdin.fileno())
    with result_path.open("wb", buffering=0) as output:
        ready_path.write_text("ready\n", encoding="ascii")
        while chunk := os.read(sys.stdin.fileno(), 4096):
            output.write(chunk)
else:
    ready_path.write_text("ready\n", encoding="ascii")
    result_path.write_bytes(sys.stdin.buffer.readline())
