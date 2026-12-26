#!/usr/bin/env python3
"""Window naming journey: real windows in an isolated headless session, named by the
scottland-window-name tool exactly as the Window-mode caption consumer runs it (with a total
invocation budget) and as a person runs it (without one).

Covers docs/window-names.md: the caption Window mode draws from the tool's result (compared by
pixels), declared and blank provenance names, title-content and title floors, recipe warnings
on every row, argument order with duplicate and missing IDs, live recipe changes, command sources that succeed, fail, time out, overflow the output cap or leave descendants behind,
the shared invocation budget, and one command run per identical invocation within a request.

usage: window-name-test.py ARTIFACTS TOOL   (run by tests/window-name-test.sh)
"""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import gi
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf

artifacts = Path(sys.argv[1]).resolve()
tool = sys.argv[2]
artifacts.mkdir(parents=True, exist_ok=True)
repo = Path(__file__).resolve().parents[1]
os.chdir(repo)
source = repo / 'tests' / 'window-name-source.py'
log = artifacts / 'source.log'
log.write_text('')
MISSING = 999999999
passed = failed = 0
clients = []
transcript = open(artifacts / 'requests.jsonl', 'w')
print(f'tool {os.path.realpath(tool)}', flush=True)


def check(ok, name, detail=None):
    global passed, failed
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok or detail is None else f' — {detail!r}'),
          flush=True)
    passed += bool(ok)
    failed += not ok
    return ok


def ipc(method, data=None):
    args = ['tests/headless.sh', 'ipc', method]
    if data is not None:
        args.append(json.dumps(data))
    return json.loads(subprocess.check_output(args, text=True))


def session_var(name):
    return subprocess.check_output(
        ['tests/headless.sh', 'run', 'sh', '-c', f'printf %s "${name}"'], text=True)


def wait(predicate, what, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = predicate()
        if result:
            return result
        time.sleep(.1)
    raise RuntimeError(f'timed out waiting for {what}')


def desktop_windows():
    return ipc('scottland/desktop-model', {'slice': 'desktop'}).get('windows', [])


def start_window(app_id, title, declared=None, title_file=None, child=None):
    """Map a window; a declared provenance name is bound through the launching process."""
    extra = [] if title_file is None and child is None else [str(title_file or '-')]
    extra += [] if child is None else [str(child)]
    process = subprocess.Popen(
        ['tests/headless.sh', 'run', 'sh', '-c',
         'read go; exec python3 tests/window-name-app.py "$@"', 'sh', app_id, title, *extra],
        stdin=subprocess.PIPE, text=True)
    clients.append(process)
    if declared is not None:
        reply = ipc('scottland/provenance-declare', {'pid': process.pid, 'name': declared})
        if not reply.get('token'):
            raise RuntimeError(f'provenance declaration failed: {reply!r}')
    process.stdin.write('go\n')
    process.stdin.flush()

    def mapped():
        for window in desktop_windows():
            if window.get('title') == title and window.get('app_id') == app_id:
                if declared is None or (window.get('provenance') or {}).get('name') == declared:
                    return window
        return None
    return wait(mapped, f'window {title!r}')['id']


def key(code, state):
    ipc('stipc/feed_key', {'key': 'KEY_' + code, 'state': state})


def caption_crop(label, window, settled=None, seconds=8):
    """Hold Alt (Window mode), then capture the strip under the window's hint badge.

    Without `settled`, waits until two captures a second apart match (the consumer's result has
    landed). Returns rows of RGB bytes."""
    key('LEFTALT', True)
    try:
        wait(lambda: ipc('scottland/hints').get('active'), 'Window mode')
        time.sleep(1.5)
        end = time.monotonic() + seconds
        previous = None
        attempt = 0
        while True:
            hint = next((h for h in ipc('scottland/hints')['hints']
                         if h['window'] == window and h.get('badge')), None)
            if hint is None:
                raise RuntimeError(f'no visible hint badge for window {window}')
            path = artifacts / f'caption-{label}-{attempt}.png'
            subprocess.check_call(['tests/headless.sh', 'run', 'grim', str(path)])
            image = GdkPixbuf.Pixbuf.new_from_file(str(path))
            badge = hint['badge']
            cx = round(badge['x'] + badge['size'] / 2)
            top = round(badge['y'] + badge['size'])
            x1, x2 = max(0, cx - 220), min(image.get_width(), cx + 220)
            y1, y2 = max(0, top), min(image.get_height(), top + 36)
            pixels, stride, channels = image.get_pixels(), image.get_rowstride(), image.get_n_channels()
            crop = [b''.join(pixels[y * stride + x * channels:y * stride + x * channels + 3]
                             for x in range(x1, x2))
                    for y in range(y1, y2)]
            (artifacts / f'caption-{label}.json').write_text(json.dumps(
                {'hint': hint, 'box': [x1, y1, x2, y2], 'capture': path.name}))
            done = settled(crop) if settled else previous is not None and difference(previous, crop) == 0
            if done or time.monotonic() > end:
                return crop
            previous = crop
            attempt += 1
            time.sleep(1)
    finally:
        key('LEFTALT', False)
        time.sleep(.5)


def difference(a, b):
    """Mean absolute channel difference between two equally sized crops (infinite otherwise)."""
    if len(a) != len(b) or any(len(x) != len(y) for x, y in zip(a, b)) or not a:
        return float('inf')
    total = sum(abs(p - q) for x, y in zip(a, b) for p, q in zip(x, y))
    return total / sum(len(x) for x in a)


def name(*args, budget_ms=None):
    """Run the tool inside the session; returns (exit code, rows, stderr, seconds)."""
    argv = [tool, '--explain']
    if budget_ms is not None:
        argv += ['--invocation-budget-ms', str(budget_ms)]
    argv += [str(arg) for arg in args]
    started = time.monotonic()
    result = subprocess.run(['tests/headless.sh', 'run', *argv], capture_output=True, text=True,
                            timeout=120)
    seconds = time.monotonic() - started
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    transcript.write(json.dumps({'argv': argv[1:], 'exit': result.returncode, 'rows': rows,
                                 'stderr': result.stderr, 'seconds': round(seconds, 3)}) + '\n')
    transcript.flush()
    return result.returncode, rows, result.stderr, seconds


def source_runs(mode, window):
    return log.read_text().splitlines().count(f'{mode} {window}')


def descendants(mode, window):
    path = Path(f'{log}.{mode}.{window}.pids')
    return [int(pid) for pid in path.read_text().split()] if path.exists() else None


def alive(pid):
    try:
        with open(f'/proc/{pid}/stat') as stat:
            return stat.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError:
        return False


def clear_descendants(mode, window):
    Path(f'{log}.{mode}.{window}.pids').unlink(missing_ok=True)


def write_recipe(recipe_id, text):
    (recipes / f'{recipe_id}.toml').write_text(text)


def q(value):
    return json.dumps(value)


def command(mode):
    return '[' + ', '.join(q(part) for part in ['python3', str(source), mode, str(log), '{window}']) + ']'


def matching(app):
    pattern = '^org\\.scottland\\.WindowName' + app + '$'
    return f'[match]\napp_id = {q(pattern)}\n'


try:
    config_home = session_var('XDG_CONFIG_HOME')
    if not config_home:
        raise RuntimeError('the headless session has no XDG_CONFIG_HOME')
    recipes = Path(config_home) / 'scottland' / 'window-names.d'
    recipes.mkdir(parents=True, exist_ok=True)

    # The drawn Window-mode caption (NC1, NC5): the consumer runs the tool with its budget and
    # draws the returned name under the hint. Crops under the badge are compared pixel for pixel:
    # the title fallback "Caption Reference Text" is the reference, a different title is the
    # negative control, and a command recipe returning the reference text over that different
    # title must draw the reference glyphs again.
    caption_title = artifacts / 'caption-title'
    caption_title.write_text('Caption Reference Text\n')
    caption_window = start_window('org.scottland.WindowNameCaption', 'Caption Reference Text',
                                  title_file=caption_title)
    ipc('stipc/move_cursor', {'x': 5, 'y': 5})
    time.sleep(1)
    reference = caption_crop('reference', caption_window)
    caption_title.write_text('Negative Control Words\n')
    wait(lambda: any(w['id'] == caption_window and w.get('title') == 'Negative Control Words'
                     for w in desktop_windows()), 'the caption window title change')
    negative = caption_crop('negative', caption_window)
    control = difference(reference, negative)
    check(control > 2, 'the negative-control title draws a distinctly different caption', control)
    write_recipe('caption', f'name = "{{text}}"\npriority = 100\n{matching("Caption")}'
                 f'[source]\nprovider = "command"\ncommand = {command("caption")}\n'
                 'output = "text"\ntimeout_ms = 2000\n')
    resolved = caption_crop('resolved', caption_window,
                            settled=lambda crop: difference(reference, crop) < control / 10)
    print(f'caption measurements: reference/negative {control:.3f}, reference/resolved '
          f'{difference(reference, resolved):.3f}, box '
          f"{json.loads((artifacts / 'caption-resolved.json').read_text())['box']}", flush=True)
    check(difference(reference, resolved) < control / 10,
          'a recipe name returned through the consumer draws the reference glyphs over a '
          'different title', (difference(reference, resolved), control))
    check(source_runs('caption', caption_window) >= 1,
          "the caption consumer ran this checkout's tool with this session's command recipe",
          log.read_text())
    (recipes / 'caption.toml').unlink()
    clients.pop().terminate()

    # Recipe warnings (WN-14): an invalid file and an unknown key appear on every named row.
    write_recipe('broken', 'name = \n')
    write_recipe('typo', f'name = "{{title}}"\nprority = 5\n{matching("Never")}')
    # A successful JSON source; the higher shadow runs the identical command and then fails on a
    # field its output lacks, so the lower recipe must reuse the cached stdout (WN-8).
    write_recipe('command-ok', f'name = "{{label}}"\npriority = 100\n{matching("Command")}'
                 f'[source]\nprovider = "command"\ncommand = {command("ok")}\ntimeout_ms = 20000\n'
                 'basis = "/basis"\n[source.fields]\nlabel = "/label"\n')
    write_recipe('command-shadow', f'name = "{{absent}}"\npriority = 101\n{matching("Command")}'
                 f'[source]\nprovider = "command"\ncommand = {command("ok")}\ntimeout_ms = 20000\n'
                 '[source.fields]\nlabel = "/label"\nabsent = "/absent"\n')
    # Two failing recipes with one command: one run, and the cached error for the second.
    for recipe_id, priority in (('failing-a', 100), ('failing-b', 99)):
        write_recipe(recipe_id, f'name = "{{text}}"\npriority = {priority}\n{matching("Failing")}'
                     f'[source]\nprovider = "command"\ncommand = {command("fail")}\n'
                     'output = "text"\ntimeout_ms = 20000\n')
    write_recipe('source-timeout', f'name = "{{text}}"\npriority = 100\n{matching("Timeout")}'
                 f'[source]\nprovider = "command"\ncommand = {command("sleep")}\n'
                 'output = "text"\ntimeout_ms = 2500\n')
    write_recipe('background', f'name = "{{text}}"\npriority = 100\n{matching("Background")}'
                 f'[source]\nprovider = "command"\ncommand = {command("bg")}\n'
                 'output = "text"\ntimeout_ms = 20000\n')
    write_recipe('oversized', f'name = "{{text}}"\npriority = 100\n{matching("Oversized")}'
                 f'[source]\nprovider = "command"\ncommand = {command("big")}\n'
                 'output = "text"\ntimeout_ms = 20000\n')

    # The process snapshot: a recipe matching an executable in the window's process tree. The
    # tool may skip that snapshot only when every requested window has a declared name.
    marker = artifacts / 'bin' / 'window-name-process-marker'
    marker.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(shutil.which('sleep'), marker)
    write_recipe('process-marker', f'name = "Process matched {{title}}"\npriority = 100\n'
                 f'{matching("Process")}process = ["window-name-process-marker"]\n')

    plain = start_window('org.scottland.WindowNamePlain', 'Quarterly report — WindowNamePlain')
    processed = start_window('org.scottland.WindowNameProcess', 'Process window', child=marker)
    declared = start_window('org.scottland.WindowNameDeclared', 'Declared window title',
                            declared='  Declared\tCaption  ')
    blank = start_window('org.scottland.WindowNameBlank', 'Blank provenance title', declared='   ')
    sourced = start_window('org.scottland.WindowNameCommand', 'Command window')
    failing = start_window('org.scottland.WindowNameFailing', 'Failing source window')
    timeout = start_window('org.scottland.WindowNameTimeout', 'Slow source window')
    background = start_window('org.scottland.WindowNameBackground', 'Background source window')
    oversized = start_window('org.scottland.WindowNameOversized', 'Oversized source window')
    budgeted = start_window('org.scottland.WindowNameBudget', 'Budget window')
    fixtures = [plain, processed, declared, blank, sourced, failing, timeout, background, oversized, budgeted]

    request = [sourced, MISSING, declared, plain, sourced, blank, failing, timeout, background,
               oversized]
    by_mode = {}
    for mode, budget in (('plain CLI', None), ('budgeted CLI', 60000)):
        log_before = {key: source_runs(*key) for key in
                      (('ok', sourced), ('fail', failing), ('bg', background), ('big', oversized))}
        clear_descendants('sleep', timeout)
        clear_descendants('bg', background)
        code, rows, stderr, seconds = name(*request, budget_ms=budget)
        by_mode[mode] = rows
        check(code == 1, f'{mode}: a missing ID makes the request exit nonzero', (code, stderr))
        check([row.get('window') for row in rows] == request,
              f'{mode}: one row per requested ID in argument order, duplicates included',
              [row.get('window') for row in rows])
        if len(rows) != len(request):
            continue
        row = dict(zip(range(len(request)), rows))
        check(row[1] == {'window': MISSING, 'error': 'no-such-window'},
              f'{mode}: a missing ID reports no-such-window', row[1])
        check(row[2]['name'] == 'Declared Caption' and row[2]['basis'] == 'declared' and
              row[2]['recipe'] is None and row[2]['fields'] == {} and row[2]['tried'] == [],
              f'{mode}: a declared provenance name wins, normalized to one line', row[2])
        check(row[3]['name'] == 'Quarterly report' and row[3]['recipe'] == 'title-content' and
              row[3]['basis'] == 'title',
              f'{mode}: an undeclared window gets its title content without the app segment', row[3])
        check(row[0]['name'] == 'Sourced Command window' and row[0]['basis'] == 'launch' and
              row[0]['recipe'] == 'command-ok' and row[0]['fields'] == {'label': 'Sourced Command window'},
              f'{mode}: a successful command source names the window with its declared basis', row[0])
        check(row[4] == row[0], f'{mode}: a duplicate ID repeats the identical row', (row[0], row[4]))
        shadow = [t for t in row[0]['tried'] if t['recipe'] == 'command-shadow']
        check(len(shadow) == 1 and 'absent' in shadow[0]['reason'],
              f'{mode}: the shadow recipe ran the shared command and fell through', row[0]['tried'])
        check(source_runs('ok', sourced) - log_before[('ok', sourced)] == 1,
              f'{mode}: the identical successful command ran once for two recipes and two IDs',
              log.read_text())
        check(row[5]['name'] == 'Blank provenance title' and row[5]['basis'] == 'title' and
              row[5]['recipe'] is None,
              f'{mode}: a blank declared name falls through to the title floor', row[5])
        tried = {t['recipe']: t['reason'] for t in row[6]['tried']}
        check(row[6]['name'] == 'Failing source window' and row[6]['basis'] == 'title' and
              'status 3' in tried.get('failing-a', '') and
              tried.get('failing-a') == tried.get('failing-b'),
              f'{mode}: a failing command falls through with the same reason for both recipes',
              row[6])
        check(source_runs('fail', failing) - log_before[('fail', failing)] == 1,
              f'{mode}: the identical failing command ran once and its error was reused',
              log.read_text())
        tried = {t['recipe']: t['reason'] for t in row[7]['tried']}
        check(row[7]['name'] == 'Slow source window' and
              tried.get('source-timeout') == 'command timed out after 2500 ms',
              f'{mode}: a command source is bounded by its own timeout', row[7])
        pids = descendants('sleep', timeout)
        check(pids is not None and not any(alive(pid) for pid in pids),
              f'{mode}: a timed-out source and its descendants are gone when the tool exits', pids)
        check(row[8]['name'] == 'Background source done' and row[8]['basis'] == 'current' and
              row[8]['recipe'] == 'background',
              f'{mode}: a text command source names the window from its first line', row[8])
        pids = descendants('bg', background)
        check(pids is not None and not any(alive(pid) for pid in pids),
              f'{mode}: a successful source leaves no background descendant behind', pids)
        tried = {t['recipe']: t['reason'] for t in row[9]['tried']}
        check(row[9]['name'] == 'Oversized source window' and
              'exceeds the 1048576-byte limit' in tried.get('oversized', ''),
              f'{mode}: output past the 1 MiB cap is a source failure', row[9])
        warned = [{w['recipe'] for w in r['warnings']} for i, r in row.items() if i != 1]
        check(all({'broken', 'typo'} <= recipes_warned for recipes_warned in warned) and
              all(r['warnings'] == row[0]['warnings'] for i, r in row.items() if i != 1) and
              any('prority' in w['reason'] for w in row[0]['warnings']),
              f'{mode}: recipe warnings appear on every row, declared ones included', row[2]['warnings'])
    check(by_mode['plain CLI'] == by_mode['budgeted CLI'],
          'both CLI modes return identical rows for the same request')

    # The process snapshot is read for an undeclared window, alone or beside a declared one.
    for mode, budget in (('plain CLI', None), ('budgeted CLI', 60000)):
        for request, label in (([processed], 'an undeclared-only'),
                               ([declared, processed], 'a mixed declared and undeclared')):
            code, rows, stderr, _ = name(*request, budget_ms=budget)
            row = rows[-1] if rows else {}
            check(code == 0 and len(rows) == len(request) and
                  row.get('name') == 'Process matched Process window' and
                  row.get('recipe') == 'process-marker' and
                  (len(rows) == 1 or rows[0] == by_mode['plain CLI'][2]),
                  f'{mode}: {label} request matches a recipe on the window\'s process tree',
                  (code, rows, stderr))

    # A request of declared windows alone, and of missing windows alone.
    for mode, budget in (('plain CLI', None), ('budgeted CLI', 60000)):
        code, rows, stderr, _ = name(declared, budget_ms=budget)
        check(code == 0 and rows == [by_mode['plain CLI'][2]],
              f'{mode}: a declared-only request returns the same declared row', (code, rows, stderr))
        code, rows, stderr, _ = name(MISSING, MISSING, budget_ms=budget)
        check(code == 1 and rows == [{'window': MISSING, 'error': 'no-such-window'}] * 2,
              f'{mode}: a missing-only request reports each missing ID and exits nonzero',
              (code, rows, stderr))
        code, rows, stderr, _ = name(budget_ms=budget)
        ids = [row.get('window') for row in rows]
        check(code == 0 and set(fixtures) <= set(ids) and len(ids) == len(set(ids)),
              f'{mode}: without IDs every window is named once', (code, ids, stderr))

    # WN-2: a recipe change applies to the next request without a restart.
    write_recipe('live-change', f'name = "Live {{title_content}}"\npriority = 50\n{matching("Plain")}')
    code, rows, _, _ = name(plain)
    check(code == 0 and rows and rows[0]['name'] == 'Live Quarterly report' and
          rows[0]['recipe'] == 'live-change', 'a new recipe applies on the next request', rows)
    (recipes / 'live-change.toml').unlink()
    code, rows, _, _ = name(plain)
    check(code == 0 and rows and rows[0]['name'] == 'Quarterly report',
          'a removed recipe stops applying on the next request', rows)

    # The shared invocation budget ends a slow source and the request; rows already settled are
    # written first, and the source's process group is gone.
    write_recipe('budget-sleep', f'name = "{{text}}"\npriority = 100\n{matching("Budget")}'
                 f'[source]\nprovider = "command"\ncommand = {command("sleep")}\n'
                 'output = "text"\ntimeout_ms = 60000\n')
    clear_descendants('sleep', budgeted)
    code, rows, stderr, seconds = name(plain, budgeted, budget_ms=4000)
    check(code == 1 and 'invocation budget expired' in stderr,
          'budget expiry ends the request with a failure', (code, stderr))
    check([row.get('window') for row in rows] == [plain] and rows[0]['name'] == 'Quarterly report',
          'rows settled before budget expiry are written; the unsettled window has none', rows)
    check(seconds < 30, 'budget expiry stops a source long before its own timeout', seconds)
    pids = descendants('sleep', budgeted)
    check(pids is not None and not any(alive(pid) for pid in pids),
          'budget expiry removes the source process group', pids)
    (recipes / 'budget-sleep.toml').unlink()
finally:
    for path in log.parent.glob(log.name + '.*.pids'):
        for pid in map(int, path.read_text().split()):
            try:
                cmdline = Path(f'/proc/{pid}/cmdline').read_bytes()
            except OSError:
                continue
            if alive(pid) and (b'sleep' in cmdline or b'window-name-source' in cmdline):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
    for process in clients:
        process.terminate()
    marker_path = str(artifacts / 'bin' / 'window-name-process-marker')
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if os.readlink(proc / 'exe') == marker_path:
                os.kill(int(proc.name), signal.SIGKILL)
        except OSError:
            pass
    for process in clients:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
    transcript.close()

print(f'{passed} passed, {failed} failed', flush=True)
sys.exit(1 if failed else 0)
