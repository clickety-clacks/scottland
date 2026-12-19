#!/usr/bin/env python3
"""Drive two guest evdev keyboards and check Wayfire window geometry."""
import json
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path
from evdev import ecodes

trace = Path(sys.argv[1])
mixed = sys.argv[2] == 'neo'
sock = socket.socket(socket.AF_UNIX); sock.settimeout(15); sock.connect(os.environ['WAYFIRE_SOCKET'])

def ipc(method, data=None):
    body = json.dumps({'method': method, 'data': data or {}}).encode()
    sock.sendall(struct.pack('<I', len(body)) + body)
    def read(n):
        out = b''
        while len(out) < n:
            chunk = sock.recv(n - len(out))
            if not chunk: raise RuntimeError('compositor disconnected')
            out += chunk
        return out
    reply = json.loads(read(struct.unpack('<I', read(4))[0]))
    if isinstance(reply, dict) and 'error' in reply: raise RuntimeError(reply)
    return reply

class Abort(Exception): pass
def need(predicate, seconds, what):
    """Wait for a newer state; a deadline aborts the scenario with the last observation."""
    end = time.monotonic() + seconds; last = None
    while time.monotonic() < end:
        last = predicate()
        if last: return last
        time.sleep(.03)
    raise Abort(f'{what}: not within {seconds} s; last {last!r}')
def views(): return ipc('window-rules/list-views')
def raw(id): return next(v for v in views() if v['id'] == id)
def geometry(id): g = raw(id)['geometry']; return (g['x'], g['y'], g['width'], g['height'])
def frames(*ids): return {i: geometry(i) for i in ids}
def focused(): return ipc('window-rules/get-focused-view').get('info', {}).get('id')
def outputs(): return sorted(ipc('window-rules/list-outputs'), key=lambda o: o['geometry']['x'])
def stable(*ids, seconds=4):
    """Wait until Wayfire's geometry of these windows stops changing (3 reads, 100 ms apart)."""
    last = None; same = 0; end = time.monotonic() + seconds
    while time.monotonic() < end:
        now = frames(*ids)
        same = same + 1 if now == last else 0
        if same >= 2: return now
        last = now; time.sleep(.1)
    raise Abort(f'geometry still changing: {last}')
GTK_APP = """import sys, gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk
app = Gtk.Application(application_id='org.scottland.HoldTest.' + sys.argv[1])
def activate(a):
    w = Gtk.ApplicationWindow(application=a, title=sys.argv[1]); w.set_default_size(400, 300); w.present()
app.connect('activate', activate); app.run([])
"""

def key(device, code, down):
    with socket.socket(socket.AF_UNIX) as sender:
        sender.connect(os.environ['GUEST_INPUT_SOCKET'])
        sender.sendall(f'{device} {code} {int(down)}\n'.encode())
        assert sender.recv(16) == b'ok\n'


def display_hint(target):
    return next((h['hint'] for h in ipc('scottland/hints')['hints']
                 if h['window'] == target and h.get('visible')), None)


def ring_visible():
    return ipc('scottland/hints')['hold_ring']['visible']


def observed_key(start, code, keyboard, state, symbol):
    with trace.open() as log:
        log.seek(start)
        for line in log:
            if (line.endswith('\n') and line.startswith(f'LAB KEY code={code} state={state} origin=')
                    and f'/Scottland guest keyboard {keyboard}/group=0/sym={symbol} previous=' in line):
                return line.strip()
    return None


def scenario(action, alt_mode, virtual_map):
    label = f'{action} {alt_mode} Alt, physical={"Neo" if mixed else "US"}, virtual={virtual_map}'
    clients = []
    held = []
    virtual = None

    def press(device, code):
        held.append((device, code))
        key(device, code, True)

    def release(device, code):
        key(device, code, False)
        held.remove((device, code))

    try:
        if virtual_map != 'absent':
            virtual = subprocess.Popen([os.environ['SCOTTLAND_VIRTUAL_KEYBOARD'], virtual_map],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            assert virtual.stdout.readline().strip() == 'ready'
        # Choose the physical seat keyboard before Alt, including the no-virtual case.
        press(0, ecodes.KEY_LEFTCTRL)
        release(0, ecodes.KEY_LEFTCTRL)
        ids = []
        for title in ('Alpha', 'Beta'):
            clients.append(subprocess.Popen([sys.executable, '-c', GTK_APP, title],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            ids.append(need(lambda: next((v['id'] for v in views() if v.get('title') == title
                                         and v.get('mapped')), None), 12, f'{label}: map {title}'))
        a, b = ids
        output = outputs()[0]['geometry']
        cx, cy = output['width'] // 2, output['height'] // 2
        for view, x, y in ((a, cx - 270, cy - 170), (b, cx + 20, cy - 110)):
            ipc('window-rules/configure-view', {'id': view, 'geometry': {
                'x': x, 'y': y, 'width': 400, 'height': 300}})
            need(lambda: geometry(view) == (x, y, 400, 300), 5, f'{label}: geometry {view}')
        ipc('window-rules/focus-view', {'id': a})
        need(lambda: focused() == a, 3, f'{label}: focused')
        before = stable(a, b)
        target = a if action == 'Solo' else b
        start = trace.stat().st_size
        press(0, ecodes.KEY_LEFTALT)
        if alt_mode == 'tapped':
            release(0, ecodes.KEY_LEFTALT)
            need(lambda: observed_key(start, ecodes.KEY_LEFTALT, 1, 0, 'Alt_L'),
                 3, f'{label}: physical Alt release')
        need(lambda: observed_key(start, ecodes.KEY_LEFTALT, 1, 1, 'Alt_L'),
             3, f'{label}: physical Alt press')
        hint = need(lambda: display_hint(target), 5, f'{label}: visible hint')
        if virtual:
            virtual.stdin.write('m')
            virtual.stdin.flush()
            assert virtual.stdout.readline().strip() == 'modifier delivered'
        for letter in hint:
            # The layout assigns a/s to this two-window fixture. Neo emits them on D/H.
            code = ecodes.ecodes['KEY_' + ({'a': 'D', 's': 'H'}[letter] if mixed else letter.upper())]
            press(1, code)
            if letter != hint[-1]:
                release(1, code)
        try:
            readback = need(lambda: observed_key(start, code, 2, 1, hint[-1]),
                            3, f'{label}: physical hint source and symbol')
            if virtual and 'wlr_virtual_keyboard_v1' not in readback.split(' previous=', 1)[1]:
                raise Abort(f'{label}: virtual keyboard did not precede the hint: {readback}')
            need(ring_visible, .45, f'{label}: ring arms')
            if action == 'Solo':
                moved = lambda: geometry(a) == before[a] and geometry(b)[0] > before[b][0] + 20
            else:
                moved = lambda: geometry(a)[1] == geometry(b)[1] and frames(a, b) != before
            need(moved, 5, f'{label}: placement while hint is held')
            after = stable(a, b)
        finally:
            release(1, code)
        if alt_mode == 'held':
            release(0, ecodes.KEY_LEFTALT)
        if ipc('scottland/hints')['active']:
            press(0, ecodes.KEY_ESC)
            release(0, ecodes.KEY_ESC)
        need(lambda: not ipc('scottland/hints')['active'], 3, f'{label}: leave Window Mode')
        assert stable(a, b) == after, f'{label}: placement did not persist'
        print(f'PASS {label}: {before} -> {after}', flush=True)
    finally:
        for device, code in reversed(held):
            key(device, code, False)
        if virtual:
            virtual.stdin.close()
            virtual.wait(timeout=5)
        for child in clients:
            child.terminate()
            child.wait(timeout=5)
        if clients:
            need(lambda: not any(v.get('title') in ('Alpha', 'Beta') and v.get('mapped')
                                 for v in views()), 5, f'{label}: fixture windows closed')


def filter_and_gather():
    """Check Space and Backslash through libinput in the US guest session."""
    titles = ('FilterFirst', 'FilterOther')
    clients = []

    def tap(device, code, symbol=None):
        start = trace.stat().st_size
        key(device, code, True)
        key(device, code, False)
        if symbol:
            for edge in (1, 0):
                need(lambda: observed_key(start, code, device + 1, edge, symbol),
                     3, f'{symbol} edge {edge} on guest keyboard {device + 1}')

    def layout(title):
        return next(row for row in ipc('scottland/layout-state')['views'] if row['title'] == title)

    try:
        screen = outputs()[0]['geometry']
        for title, fraction in zip(titles, (.5, .86)):
            clients.append(subprocess.Popen([sys.executable, '-c', GTK_APP, title],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            item = need(lambda: next((v for v in views() if v.get('title') == title
                                      and v.get('mapped')), None), 12, f'map {title}')
            x = round(screen['width'] * fraction) - 200
            y = screen['height'] // 2 - 150
            ipc('window-rules/configure-view', {'id': item['id'], 'geometry': {
                'x': x, 'y': y, 'width': 400, 'height': 300}})
            need(lambda: geometry(item['id']) == (x, y, 400, 300), 5, f'place {title}')
        center, resident = (layout(title)['id'] for title in titles)
        need(lambda: layout(titles[0])['zone'] == 'center'
             and layout(titles[1])['zone'] == 'continuous', 5, 'center and periphery fixture')
        ipc('window-rules/focus-view', {'id': center})
        need(lambda: focused() == center, 3, 'focus center fixture')
        tap(0, ecodes.KEY_LEFTALT, 'Alt_L')
        need(lambda: display_hint(center), 5, 'Alt tap shows Window Mode')
        tap(1, ecodes.KEY_SPACE, 'space')
        for character in 'FIRST':
            tap(1, ecodes.ecodes['KEY_' + character])
        need(lambda: layout(titles[0])['opacity'] > 0 and layout(titles[1])['opacity'] == 0,
             5, 'physical Space opens filter and the query hides the nonmatch')
        tap(1, ecodes.KEY_ESC)
        need(lambda: layout(titles[1])['opacity'] > 0 and display_hint(resident),
             5, 'Escape clears filter and keeps Window Mode')
        before = stable(center, resident)
        tap(1, ecodes.KEY_BACKSLASH, 'backslash')
        need(lambda: geometry(resident)[0] < before[resident][0], 5,
             'physical Backslash gathers the right periphery window toward center')
        assert geometry(center) == before[center] and display_hint(center)
        print(f'PASS physical Space filter and Backslash Gather: {before} -> {stable(center, resident)}',
              flush=True)
    finally:
        for child in clients:
            child.terminate()
            child.wait(timeout=5)
        if ipc('scottland/hints')['active']:
            tap(0, ecodes.KEY_ESC)


failures = 0
case_count = 12
if not mixed:
    case_count += 1
    try:
        filter_and_gather()
    except (Abort, AssertionError) as error:
        failures += 1
        print(f'FAIL {error}', flush=True)
for virtual_map in ('absent', 'us', 'neo'):
    for action in ('Pair', 'Solo'):
        for alt_mode in ('held', 'tapped'):
            try:
                scenario(action, alt_mode, virtual_map)
            except (Abort, AssertionError) as error:
                failures += 1
                print(f'FAIL {error}', flush=True)
print(f'{case_count - failures} scenarios passed, {failures} failed', flush=True)
sys.exit(bool(failures))
