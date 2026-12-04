#!/usr/bin/env python3
"""Disposable-guest driver. Never run on a workstation or a host installation."""
import hashlib
import json
import os
from pathlib import Path
import pty
import re
import select
import shlex
import subprocess
import sys
import time

ROOT = Path('/home/omarchy/release')


def run(command, **kw):
    return subprocess.run(command, check=True, **kw)


def output(command):
    return subprocess.check_output(command, text=True)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def consent(command, name):
    """A real PTY: keep the prompts visible and identify every simulated answer."""
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(command[0], command, os.environ)
    transcript = open(ROOT / (name + '.transcript'), 'wb')
    pending = ''
    events = []
    deadline = time.monotonic() + 420
    patterns = [(r'Type yes to[^\r\n]*: ', 'yes\n', 'trust-key'),
                (r'Begin signed package setup\? \[y/N\] ', 'y\n', 'begin-setup'),
                (r'\[sudo\] password for [^:]+: ', 'omarchy\n', 'guest-sudo-password'),
                (r'Proceed with installation\? \[Y/n\] ', 'y\n', 'package-review'),
                (r'Press Enter to close this guide\. ', '\n', 'close-guide')]
    try:
        while time.monotonic() < deadline:
            if select.select([fd], [], [], .25)[0]:
                try:
                    chunk = os.read(fd, 65536)
                except OSError:
                    _, status = os.waitpid(pid, 0)
                    return os.waitstatus_to_exitcode(status), events
                if not chunk:
                    _, status = os.waitpid(pid, 0)
                    return os.waitstatus_to_exitcode(status), events
                transcript.write(chunk)
                transcript.flush()
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
                pending += chunk.decode(errors='replace')
                for pattern, answer, action in patterns:
                    match = re.search(pattern, pending)
                    if match:
                        events.append({'prompt': match[0], 'simulated_action': action})
                        notice = f'\r\n[DISPOSABLE TEST: consenting to {action}]\r\n'
                        # sudo's nested PTY may still be changing input mode when
                        # the prompt arrives. Type as a person would, after it settles.
                        time.sleep(.3)
                        os.write(fd, answer.encode())
                        sys.stdout.write(notice)
                        pending = pending[match.end():]
            ended, status = os.waitpid(pid, os.WNOHANG)
            if ended:
                return os.waitstatus_to_exitcode(status), events
        raise RuntimeError('consent PTY timed out or closed before process exit')
    finally:
        transcript.close()
        os.close(fd)
        (ROOT / (name + '.consent.json')).write_text(json.dumps(events))


def bootstrap():
    os.environ.update(PATH='/usr/local/bin:/usr/bin:/bin', OMARCHY_PATH='/usr/share/omarchy')
    # This is the image's documented public test password, never a host credential.
    print('DISPOSABLE TEST: authorizing fixture transport setup with the guest default password', flush=True)
    run(['sudo', '-S', 'true'], input=b'omarchy\n', stdout=subprocess.DEVNULL)
    cm = json.loads((ROOT / 'candidate/manifest.json').read_text())
    fm = json.loads((ROOT / 'fixtures/manifest.json').read_text())
    mapping = {}
    for label, manifest in [('candidate', cm), ('fixtures', fm)]:
        for url, relative in manifest['urls'].items():
            path = ROOT / label / relative
            if sha(path) != manifest['files'][relative]:
                raise ValueError('staged fixture digest mismatch: ' + relative)
            mapping[url] = str(path)
    (ROOT / 'urls.json').write_text(json.dumps(mapping))
    curl = '''#!/usr/bin/python3
import json,os,sys
from pathlib import Path
root=Path('/home/omarchy/release')
mapping=json.loads((root/'urls.json').read_text())
args=sys.argv[1:]
for i,arg in enumerate(args):
 if arg.startswith(('https://','http://')):
  if arg not in mapping: raise SystemExit('UNDECLARED FIXTURE URL: '+arg)
  with (root/'downloads.jsonl').open('a') as log: log.write(json.dumps({'url':arg,'file':mapping[arg]})+'\\n')
  args[i]=Path(mapping[arg]).as_uri()
# The original URL restrictions still apply to the requested URL; file is only
# the declared, offline test transport (the VM has no outbound network).
os.execv('/usr/bin/curl',['curl',*args,'--proto','+file'])
'''
    pacman = '''#!/usr/bin/python3
import hashlib,json,os,subprocess,sys
from pathlib import Path
args=sys.argv[1:]; conf='/etc/pacman.conf'
if '--config' in args: conf=args[args.index('--config')+1]
if any(a.startswith('-') and 'U' in a for a in args):
 setting=subprocess.check_output(['/usr/bin/pacman-conf','--config',conf,'LocalFileSigLevel'],text=True)
 archives={a:hashlib.sha256(Path(a).read_bytes()).hexdigest() for a in args if a.endswith('.pkg.tar.zst') and Path(a).is_file()}
 with open('/home/omarchy/release/pacman.jsonl','a') as log:log.write(json.dumps({'args':args,'LocalFileSigLevel':setting,'archive_sha256':archives})+'\\n')
os.execv('/usr/bin/pacman',['pacman',*args])
'''
    terminal = '''#!/bin/bash
# Preserve the actual visible terminal; only its child gets consent automation.
exec /usr/bin/xdg-terminal-exec "${@:1:1}" /usr/bin/python3 /home/omarchy/release/guest.py --terminal "${@:2}"
'''
    # Service.qml passes --app-id=... as one argument, followed by bash and setup.sh.
    for name, body in [('curl', curl), ('pacman', pacman), ('xdg-terminal-exec', terminal)]:
        path = ROOT / name
        path.write_text(body)
        run(['sudo', '-n', 'install', '-m755', str(path), '/usr/local/bin/' + name])
    # The pacman recorder is written by root; subsequent evidence reads are public.
    for url in ('https://github.com/clickety-clacks/scottland',
                'https://github.com/clickety-clacks/scottland.git'):
        run(['git', 'config', '--global', '--add', 'url.file:///home/omarchy/release/source.insteadOf', url])
    return cm, fm


def key_script(cm, fm):
    key_url = next(url for url in {**fm['urls'], **cm['urls']} if url.endswith('/gooarchy.asc'))
    return f'''curl -fsSL {shlex.quote(key_url)} -o /tmp/test-key.asc
gpg --show-keys --with-fingerprint /tmp/test-key.asc
test "$(gpg --batch --show-keys --with-colons /tmp/test-key.asc | awk -F: '$1=="fpr" {{print $10;exit}}')" = F56B5368815D6C607C41265A69FCC98C28CD08EC
read -r -p 'Type yes to trust the displayed signing key: ' answer
test "$answer" = yes
sudo pacman-key --add /tmp/test-key.asc
sudo pacman-key --lsign-key F56B5368815D6C607C41265A69FCC98C28CD08EC
'''


def stock_readme_url(cm, fm):
    text = (ROOT / 'source/README.md').read_text()
    _, heading, text = text.partition('## Install and upgrade on Omarchy\n')
    section = text.split('\n## ', 1)[0]
    _, baseline, text = section.partition('**Stock x86_64 Omarchy 4.5.0-3:**')
    if not heading or not baseline:
        raise ValueError('README no longer documents the stock archive route')
    stock = text.split('\n\n', 1)[0]
    link = re.search(r'\]\(([^)\s]*stock-4\.5\.sh)\)', stock)
    if not link:
        raise ValueError('README stock archive route lacks an installer link')
    url = link[1]
    raw = 'https://raw.githubusercontent.com/clickety-clacks/scottland/'
    if url in ('omarchy/install/stock-4.5.sh', './omarchy/install/stock-4.5.sh'):
        revision = output(['git', '-C', str(ROOT / 'source'), 'rev-parse', 'HEAD']).strip()
        url = raw + revision + '/omarchy/install/stock-4.5.sh'
    else:
        url = url.replace('https://github.com/clickety-clacks/scottland/blob/', raw, 1)
    if not re.fullmatch(re.escape(raw) + r'[0-9a-f]{40}/omarchy/install/stock-4\.5\.sh', url):
        raise ValueError('README stock archive link is not an exact source revision')
    expected = sha(ROOT / 'source/omarchy/install/stock-4.5.sh')
    bound = [(ROOT / label / manifest['urls'][url], manifest['files'][manifest['urls'][url]])
             for label, manifest in [('candidate', cm), ('fixtures', fm)] if url in manifest['urls']]
    if len(bound) != 1 or bound[0][1] != expected or sha(bound[0][0]) != expected:
        raise ValueError('README installer link does not target the exact candidate helper')
    return url


def route_command(route, cm, fm):
    if route == 'script':
        return f'curl -fsSL {shlex.quote(cm["script_url"])} -o /tmp/candidate-install.sh; bash /tmp/candidate-install.sh'
    if route == 'github':
        downloads = 'mkdir -p /tmp/github-packages\n'
        packages = []
        for label, manifest in [('fixtures', fm), ('candidate', cm)]:
            for name in manifest['packages']:
                for suffix in ('', '.sig'):
                    relative = name + suffix
                    url = next(u for u, p in manifest['urls'].items() if p == relative and
                               (label == 'fixtures' or u.startswith('https://github.com/')))
                    target = '/tmp/github-packages/' + Path(relative).name
                    downloads += f'curl -fsSL {shlex.quote(url)} -o {shlex.quote(target)}\n'
                packages.append('/tmp/github-packages/' + Path(name).name)
        database = ROOT / 'candidate' / cm['database']
        return key_script(cm, fm) + downloads + f'''
sudo pacman-key --verify {shlex.quote(str(database)+'.sig')} {shlex.quote(str(database))}
printf '[options]\\nArchitecture = auto\\nLocalFileSigLevel = Required TrustedOnly\\n' > /tmp/local-package.conf
sudo pacman --config /tmp/local-package.conf -U {shlex.join(packages)}
scottland-omarchy-setup
'''
    if route == 'readme':
        url = stock_readme_url(cm, fm)
        return f'curl -fsSL {shlex.quote(url)} -o /tmp/readme-install.sh; bash /tmp/readme-install.sh'
    raise ValueError(route)


def verify(cm, baseline, config):
    after = dict(line.split(' ', 1) for line in output(['/usr/bin/pacman', '-Q']).splitlines())
    changes = {name: [version, after.get(name)] for name, version in baseline.items() if after.get(name) != version}
    if changes:
        raise ValueError('baseline packages changed: ' + json.dumps(changes))
    installed = []
    for relative in cm['packages']:
        archive = str(ROOT / 'candidate' / relative)
        info = output(['bsdtar', '-xOf', archive, '.PKGINFO'])
        name = re.search(r'^pkgname = (.+)$', info, re.M)[1]
        version = re.search(r'^pkgver = (.+)$', info, re.M)[1]
        if after.get(name) != version:
            raise ValueError('installed candidate version differs: ' + name)
        installed.append({'package': name, 'version': version,
                          'architecture': re.search(r'^arch = (.+)$', info, re.M)[1],
                          'archive_sha256': sha(archive), 'signature_sha256': sha(archive + '.sig')})
    if Path('/usr/share/scottland/source/base.commit').read_text().strip() != cm['package_source_sha']:
        raise ValueError('installed package source SHA differs')
    database = str(ROOT / 'candidate' / cm['database'])
    run(['sudo', '-n', 'pacman-key', '--verify', database + '.sig', database])
    # Exercise the real signature verifier, including a deliberately changed copy.
    archive = ROOT / 'candidate' / cm['core_package']
    corrupt = ROOT / 'corrupt-archive'
    corrupt.write_bytes(archive.read_bytes() + b'altered by disposable signature test')
    rejected = subprocess.run(['sudo', '-n', 'pacman-key', '--verify', str(archive)+'.sig', str(corrupt)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    if not rejected:
        raise ValueError('altered archive was accepted by signature verification')
    run(['sudo', '-n', '/usr/bin/pacman', '-Dk'])
    if config != {p: sha(p) for p in config}:
        raise ValueError('stock package repository configuration changed')
    transactions = [json.loads(line) for line in (ROOT / 'pacman.jsonl').read_text().splitlines()]
    if not transactions or any('Required' not in t['LocalFileSigLevel'] for t in transactions):
        raise ValueError('local package transaction did not require signatures')
    used = {h for t in transactions for h in t['archive_sha256'].values()}
    if any(cm['files'][cm[k]] not in used for k in ('core_package', 'adapter_package')):
        raise ValueError('candidate core or adapter bytes were not used in the transaction')
    return {'new_packages': {k: v for k, v in after.items() if k not in baseline},
            'installed_packages': installed,
            'omarchy_version': after['omarchy'], 'adapter_version': after['scottland-omarchy'],
            'wayfire_version': after['wayfire'],
            'baseline_changes': changes, 'signature_transactions': transactions,
            'altered_archive_rejected': True}


def main(route):
    result = {'status': 'fail'}
    try:
        cm, fm = bootstrap()
        baseline = dict(line.split(' ', 1) for line in output(['/usr/bin/pacman', '-Q']).splitlines())
        config = {p: sha(p) for p in ['/etc/pacman.conf', '/etc/pacman.d/mirrorlist']}
        if baseline.get('omarchy') != '4.5.0-3' or 'scottland' in baseline:
            raise ValueError('guest is not the clean stock baseline')
        if route == 'plugin':
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                ready = subprocess.run(['omarchy-shell', 'shell', 'ping'], capture_output=True)
                if ready.returncode == 0:
                    break
                time.sleep(.5)
            else:
                raise ValueError('stock Omarchy shell did not become ready')
            # Real stock add leaves disabled; real enable must launch the visible guide.
            added = subprocess.run(['omarchy', 'plugin', 'install', 'https://github.com/clickety-clacks/scottland', '--yes'],
                                   capture_output=True, text=True)
            result['add_command'] = {'exit_code': added.returncode, 'stdout': added.stdout, 'stderr': added.stderr}
            print(added.stdout, added.stderr, flush=True)
            installed_source = Path.home() / '.config/omarchy/plugins/scottland.install'
            expected_source = output(['git', '-C', str(ROOT / 'source'), 'rev-parse', 'HEAD']).strip()
            if output(['git', '-C', str(installed_source), 'rev-parse', 'HEAD']).strip() != expected_source:
                raise ValueError('stock Add Plugin did not install the candidate checkout')
            deadline = time.monotonic() + 30
            plugins = []
            while time.monotonic() < deadline:
                readback = subprocess.run(['omarchy', 'plugin', 'list', '--json'], capture_output=True, text=True)
                if readback.returncode:
                    time.sleep(.5)
                    continue
                plugins = json.loads(readback.stdout)
                if any(p['id'] == 'scottland.install' and p.get('enabled') is False for p in plugins):
                    break
                time.sleep(.5)
            else:
                raise ValueError('stock add did not report the setup plugin disabled: ' + json.dumps(plugins))
            result['plugin_after_add'] = plugins
            enabled = subprocess.run(['omarchy', 'plugin', 'enable', 'scottland.install'],
                                     capture_output=True, text=True)
            result['enable_command'] = {'exit_code': enabled.returncode,
                                        'stdout': enabled.stdout, 'stderr': enabled.stderr}
            print(enabled.stdout, enabled.stderr, flush=True)
            # Enabling starts a guide that disables its launcher. That can close
            # the enable IPC reply after committing. Never retry the mutation:
            # only actual terminal completion and installed/session proof count.
            deadline = time.monotonic() + 450
            while not (ROOT / 'terminal.result.json').exists() and time.monotonic() < deadline:
                time.sleep(.5)
            terminal = json.loads((ROOT / 'terminal.result.json').read_text())
            if terminal['exit_code']:
                raise ValueError('visible setup terminal failed')
            result['consent'] = terminal['consent']
        else:
            command = route_command(route, cm, fm)
            result['command'] = command
            status, events = consent(['bash', '-ec', command], route)
            result['consent'] = events
            if status:
                raise ValueError(f'route command exited {status}')
        if not any(e['simulated_action'] == 'trust-key' for e in result['consent']):
            raise ValueError('no visible signing-key consent observed')
        result.update(verify(cm, baseline, config))
        run(['systemd-run', '--user', '--collect', '--unit=release-switch', '/usr/bin/scottland-switch', '--to', 'scottland'])
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            env = output(['systemctl', '--user', 'show-environment'])
            pids = subprocess.run(['pgrep', '-u', str(os.getuid()), '-x', 'wayfire'], capture_output=True, text=True).stdout.split()
            if 'XDG_CURRENT_DESKTOP=Scottland:Wayfire:wlroots' in env and pids:
                mapped = Path('/proc/' + pids[0] + '/maps').read_text()
                plugins = {line.split()[-1] for line in mapped.splitlines() if 'scottland.so' in line}
                if plugins:
                    shell = subprocess.run(['scottland-exec', '--', 'omarchy-shell', 'shell', 'ping'],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if shell.returncode:
                        time.sleep(.5)
                        continue
                    archive = str(ROOT / 'candidate' / cm['core_package'])
                    member = next(p for p in output(['bsdtar', '-tf', archive]).splitlines() if p.endswith('scottland.so'))
                    expected = hashlib.sha256(subprocess.check_output(['bsdtar', '-xOf', archive, member])).hexdigest()
                    if any(sha(p) != expected for p in plugins):
                        raise ValueError('mapped plugin differs from candidate archive')
                    result.update(mapped_plugin_sha256=expected, mapped_plugin_paths=sorted(plugins),
                                  wayfire_pid=int(pids[0]), desktop='Scottland:Wayfire:wlroots')
                    subprocess.Popen(['scottland-exec', '--', 'foot', '--app-id=scottland.release.proof',
                                      '--title=Scottland install proof', 'sh', '-c',
                                      'printf "Scottland release installation verified\\n"; sleep 90'],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    rendered = time.monotonic() + 30
                    while time.monotonic() < rendered:
                        views = subprocess.run(['scottland-ctl', 'windows'], capture_output=True, text=True)
                        if views.returncode == 0 and 'scottland.release.proof' in views.stdout:
                            result['rendered_test_window'] = views.stdout
                            break
                        time.sleep(.5)
                    else:
                        raise ValueError('Scottland did not map the desktop render-proof window')
                    run(['scottland-exec', '--', 'grim', str(ROOT / 'desktop.png')])
                    result['status'] = 'pass'
                    return
            time.sleep(.5)
        raise ValueError('real Scottland session with mapped candidate plugin did not start')
    except Exception as error:
        result['error'] = str(error)
        print('FAIL:', error, flush=True)
    finally:
        if (ROOT / 'downloads.jsonl').exists():
            result['downloads'] = [dict(json.loads(line), sha256=sha(json.loads(line)['file']))
                                   for line in (ROOT / 'downloads.jsonl').read_text().splitlines()]
        (ROOT / 'result.json').write_text(json.dumps(result, indent=2) + '\n')


if __name__ == '__main__':
    if sys.argv[1] == '--terminal':
        os.environ.update(PATH='/usr/local/bin:/usr/bin:/bin', OMARCHY_PATH='/usr/share/omarchy')
        status, events = consent(sys.argv[2:], 'terminal')
        (ROOT / 'terminal.result.json').write_text(json.dumps({'exit_code': status, 'consent': events}))
        raise SystemExit(status)
    main(sys.argv[1])
