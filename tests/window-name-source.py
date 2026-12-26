#!/usr/bin/env python3
"""A command recipe source for tests/window-name-test.py.

usage: window-name-source.py MODE LOG WINDOW

Every invocation appends "MODE WINDOW" to LOG, so the test can count how often
scottland-window-name ran an identical command. Modes:
  ok      JSON {"label": "Sourced <title>", "basis": "launch"} from the stdin window fields
  fail    exit status 3
  sleep   start a background descendant, record its pid and this pid, then sleep
  bg      start a background descendant, record its pid, print one text line and exit 0
  big     print more than the 1 MiB output cap
  caption print the caption journey's reference text
"""
import json
import os
import subprocess
import sys
import time

mode, log, window = sys.argv[1:4]
fields = json.load(sys.stdin)
with open(log, 'a') as record:
    record.write(f'{mode} {window}\n')


def descendant():
    child = subprocess.Popen(['sleep', '300'], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(f'{log}.{mode}.{window}.pids', 'w') as pids:
        pids.write(f'{os.getpid()} {child.pid}\n')


if mode == 'ok':
    print(json.dumps({'label': 'Sourced ' + fields['title'], 'basis': 'launch'}))
elif mode == 'fail':
    sys.exit(3)
elif mode == 'sleep':
    descendant()
    time.sleep(60)
elif mode == 'bg':
    descendant()
    print('Background source done')
elif mode == 'caption':
    print('Caption Reference Text')
elif mode == 'big':
    sys.stdout.write('x' * (1024 * 1024 + 4096))
else:
    sys.exit(f'unknown mode {mode}')
