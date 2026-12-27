#!/usr/bin/env python3
"""Contract failures must not become a passing release result."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch, Mock
import zlib

spec = importlib.util.spec_from_file_location('vm_release', Path(__file__).with_name('omarchy-vm-release-check.py'))
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)
guest_spec = importlib.util.spec_from_file_location('vm_guest', Path(__file__).with_name('omarchy-vm-guest.py'))
guest = importlib.util.module_from_spec(guest_spec)
guest_spec.loader.exec_module(guest)


class ContractTests(unittest.TestCase):
    def test_setup_terminal_preserves_options_and_execution_separators(self):
        setup = Path('/tmp/plugin fixture/omarchy/install/setup.sh')
        for prefix in (['--app-id=org.omarchy.terminal'],
                       ['--app-id=org.omarchy.terminal', '-e'],
                       ['--title=Setup guide', '--dir=/tmp/a directory', '--'], []):
            for command in (['bash', str(setup)], ['bash', '-eu', '--', str(setup), 'argument with spaces']):
                actual = guest.terminal_arguments(prefix + command, setup)
                driver = ['/usr/bin/python3', str(guest.ROOT / 'guest.py'), '--terminal']
                self.assertEqual(actual, prefix + driver + command)
                self.assertEqual(actual[actual.index('--terminal') + 1], 'bash')

    def test_unrelated_terminal_calls_are_forwarded_unchanged(self):
        setup = Path('/tmp/plugin fixture/omarchy/install/setup.sh')
        for argv in ([], ['-e', 'htop'], ['--app-id=other', '--', 'bash', '/tmp/other/setup.sh'],
                     ['--title=Unrelated', 'bash', '-c', str(setup)], ['--hold']):
            self.assertEqual(guest.terminal_arguments(argv, setup), argv)

    def test_unrelated_terminal_dispatch_does_not_write_setup_result(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            argv = ['-e', 'htop']
            with patch.object(guest, 'ROOT', root), patch.object(guest.os, 'execv') as execute:
                guest.terminal_dispatch(argv)
            execute.assert_called_once_with('/usr/bin/xdg-terminal-exec', ['xdg-terminal-exec', *argv])
            self.assertFalse((root / 'terminal.result.json').exists())
            self.assertEqual(json.loads((root / 'terminal-invocations.jsonl').read_text()),
                             {'argv': argv, 'setup_wrapped': False})

    @staticmethod
    def png(rows, channels=3, filters=None):
        width, height = len(rows[0]) // channels, len(rows)
        def chunk(kind, data):
            body = kind + data
            return struct.pack('>I', len(data)) + body + struct.pack('>I', zlib.crc32(body))
        header = struct.pack('>IIBBBBB', width, height, 8, 2 if channels == 3 else 6, 0, 0, 0)
        filters = filters or [0] * height
        raw = b''.join(bytes((mode,)) + row for mode, row in zip(filters, rows))
        return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')

    def test_render_proof_requires_adjacent_pattern_in_visible_pixels(self):
        green, purple = guest.PROOF_GREEN, guest.PROOF_PURPLE
        black = self.png([bytes(96 * 3)] * 4)
        notifications_only = self.png([bytes(32 * 3) + b'\x80\xa0\xe0' * 64] * 4)
        separated_colors = self.png([green * 32, purple * 32, green * 32])
        for image in (black, notifications_only, separated_colors):
            self.assertIsNone(guest.rendered_proof(image))
        marker = self.png([green * 32 + purple * 32 + green * 32])
        observed = guest.rendered_proof(marker)
        self.assertEqual((observed['x'], observed['y']), (0, 0))
        self.assertEqual(observed['capture_sha256'], guest.hashlib.sha256(marker).hexdigest())
        rgba = b''.join(color + b'\xff' for color in [green] * 32 + [purple] * 32 + [green] * 32)
        self.assertIsNotNone(guest.rendered_proof(self.png([rgba], channels=4)))
        transparent = b''.join(color + b'\0' for color in [green] * 32 + [purple] * 32 + [green] * 32)
        self.assertIsNone(guest.rendered_proof(self.png([transparent], channels=4)))

    def test_grim_png_row_filters_preserve_known_pixels(self):
        green, purple = guest.PROOF_GREEN, guest.PROOF_PURPLE
        marker = green * 8 + purple * 8 + green * 8
        zero = bytes(len(marker))
        # Literal Sub and Average residuals for these known RGB blocks.
        sub = green + bytes(21) + bytes((140, 116, 70)) + bytes(21) + bytes((116, 140, 186)) + bytes(21)
        average = green + bytes((20, 90, 45)) * 7 + bytes((160, 206, 115)) + bytes((90, 20, 80)) * 7 + bytes((206, 160, 10)) + bytes((20, 90, 45)) * 7
        cases = [([sub], [1], [marker]), ([marker, zero], [0, 2], [marker, marker]),
                 ([zero, average], [0, 3], [zero, marker]), ([marker, zero], [0, 4], [marker, marker])]
        for encoded, modes, expected in cases:
            self.assertEqual([row for _, row in guest.png_rows(self.png(encoded, filters=modes))], expected)

    def test_capture_readiness_waits_for_observable_marker_and_keeps_exact_frame(self):
        black = self.png([bytes(96 * 3)])
        marker = self.png([guest.PROOF_GREEN * 32 + guest.PROOF_PURPLE * 32 + guest.PROOF_GREEN * 32])
        capture = Mock(side_effect=[black, black, marker])
        now = [0.0]
        def pause(seconds):
            now[0] += seconds
        observed = guest.wait_for_rendered_capture(capture, 1.0, clock=lambda: now[0], pause=pause)
        self.assertEqual(capture.call_count, 3)
        self.assertEqual(observed['capture_sha256'], guest.hashlib.sha256(marker).hexdigest())

    def test_black_capture_expires_without_becoming_a_pass(self):
        black = self.png([bytes(96 * 3)])
        now = [0.0]
        def pause(seconds):
            now[0] += seconds
        capture = Mock(return_value=black)
        with self.assertRaisesRegex(ValueError, 'not visibly rendered.*pattern absent'):
            guest.wait_for_rendered_capture(capture, .5, clock=lambda: now[0], pause=pause)
        self.assertEqual(capture.call_count, 2)

    def test_late_rendered_capture_does_not_extend_readiness_deadline(self):
        marker = self.png([guest.PROOF_GREEN * 32 + guest.PROOF_PURPLE * 32 + guest.PROOF_GREEN * 32])
        now = [0.0]
        def capture():
            now[0] = 2.0
            return marker
        with self.assertRaisesRegex(ValueError, 'after the observation deadline'):
            guest.wait_for_rendered_capture(capture, 1.0, clock=lambda: now[0], pause=lambda _: None)

    def test_interrupted_guest_start_terminates_its_owned_qemu(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'key.pub').write_text('public test key')
            (root / 'cmdline').write_text('test kernel arguments')
            process = Mock()
            process.poll.return_value = None
            with patch.object(vm, 'run'), patch.object(vm.subprocess, 'Popen', return_value=process), \
                    patch.object(vm.Guest, 'ssh', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    vm.Guest(root, root).__enter__()
            process.terminate.assert_called_once_with()
            process.wait.assert_called_once_with(timeout=15)

    def test_failed_boot_entry_preserves_each_routes_console_and_last_ssh_error(self):
        # Exercise the command entry, real Guest lifecycle and report writer.
        # Only external VM tools are fixtures; no guest image is booted here.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate, fixtures, image, tools = [root / n for n in ('candidate', 'fixtures', 'image', 'bin')]
            for directory in (candidate, fixtures, image, tools):
                directory.mkdir()
            source = candidate / 'source'
            installer = source / 'omarchy/install/stock-4.5.sh'
            installer.parent.mkdir(parents=True)
            installer.write_text('fixture installer\n')
            subprocess.run(['git', 'init', '-q', str(source)], check=True)
            subprocess.run(['git', '-C', str(source), 'add', '.'], check=True)
            subprocess.run(['git', '-C', str(source), '-c', 'user.name=Test', '-c',
                            'user.email=test@example.invalid', 'commit', '-qm', 'Fixture'], check=True)
            revision = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
            names = ['repo.db', 'repo.db.sig', 'core.pkg', 'core.pkg.sig', 'adapter.pkg', 'adapter.pkg.sig']
            for name in names:
                (candidate / name).write_text(name)
            url = 'https://example.invalid/install.sh'
            files = {n: vm.digest(candidate / n) for n in names}
            files['source/omarchy/install/stock-4.5.sh'] = vm.digest(installer)
            (candidate / 'manifest.json').write_text(json.dumps(dict(
                files=files, packages=['core.pkg', 'adapter.pkg'],
                urls={url: 'source/omarchy/install/stock-4.5.sh'}, script_url=url,
                database='repo.db', core_package='core.pkg', adapter_package='adapter.pkg')))
            (fixtures / 'baseline').write_text('fixture baseline')
            (fixtures / 'manifest.json').write_text(json.dumps(dict(
                files={'baseline': vm.digest(fixtures / 'baseline')}, packages=[], urls={})))
            for name in ('base.qcow2', 'vmlinuz', 'initrd', 'cmdline'):
                (image / name).write_text('fixture ' + name)
            (image / 'SHA256SUMS').write_text(''.join(
                vm.digest(image / n) + '  ' + n + '\n' for n in ('base.qcow2', 'vmlinuz', 'initrd', 'cmdline')))
            driver = tools / 'driver'
            driver.write_text("""#!/usr/bin/env python3
import json, pathlib, sys, time
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
if name == 'ssh-keygen':
    pathlib.Path(args[args.index('-f') + 1] + '.pub').write_text('fixture public key')
elif name == 'qemu-img':
    pathlib.Path(args[-1]).touch()
elif name == 'qemu-system-x86_64':
    serial = pathlib.Path(args[args.index('-serial') + 1].removeprefix('file:'))
    cmdline = args[args.index('-append') + 1]
    assert 'console=tty0' in cmdline and 'console=ttyS0,115200' in cmdline
    serial.write_text('console boot evidence: ' + serial.parent.name + '\\n')
    (serial.parent / 'qemu-args.json').write_text(json.dumps(args))
    print('fixture QEMU stopped before SSH', flush=True)
elif name == 'ssh':
    assert args[:2] == ['-F', '/dev/null'], 'guest SSH must skip host configuration'
    state = pathlib.Path(args[args.index('-i') + 1]).parent
    for _ in range(500):
        if (state / 'qemu-args.json').exists():
            break
        time.sleep(.01)
    print('earlier SSH diagnostic', file=sys.stderr)
    print('final SSH error: connection refused', file=sys.stderr)
    sys.exit(255)
""")
            driver.chmod(0o755)
            for name in ('ssh-keygen', 'qemu-img', 'qemu-system-x86_64', 'ssh'):
                (tools / name).symlink_to(driver)
            out = root / 'result'
            # The tiny fixture image is deliberately not the production image.
            # Run main() unchanged after binding its expected image identity.
            entry = ('import importlib.util,sys; '
                     's=importlib.util.spec_from_file_location("release",sys.argv.pop(1)); '
                     'm=importlib.util.module_from_spec(s); s.loader.exec_module(m); '
                     'm.BASE_SHA=sys.argv.pop(1); sys.exit(m.main())')
            result = subprocess.run([sys.executable, '-c', entry, str(Path(vm.__file__)),
                vm.digest(image / 'base.qcow2'), '--candidate-dir', str(candidate),
                '--fixtures-dir', str(fixtures), '--image-dir', str(image),
                '--source-sha', revision, '--output-dir', str(out)],
                env={**os.environ, 'PATH': str(tools) + os.pathsep + os.environ['PATH'],
                     'TMPDIR': str(root)}, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 1, result.stderr)
            report = json.loads((out / 'result.json').read_text())
            self.assertEqual(report['status'], 'fail')
            self.assertNotIn('error', report, report)
            self.assertTrue(report['base_unchanged'])
            self.assertEqual([r['route'] for r in report['routes']], list(vm.ROUTES))
            for row in report['routes']:
                route = row['route']
                self.assertEqual(row['status'], 'fail')
                self.assertEqual(row['error'], 'guest did not reach SSH: final SSH error: connection refused')
                self.assertEqual((out / (route + '-serial.log')).read_text(),
                                 'console boot evidence: ' + route + '\n')
                self.assertIn('QEMU stopped before SSH', (out / (route + '-qemu.log')).read_text())
            self.assertFalse(list(root.glob('scottland-release-*')))

    def test_stock_readme_links_bind_exact_checkout_bytes(self):
        revision = 'a' * 40
        raw = f'https://raw.githubusercontent.com/clickety-clacks/scottland/{revision}/omarchy/install/stock-4.5.sh'
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            helper = root / 'source/omarchy/install/stock-4.5.sh'
            helper.parent.mkdir(parents=True)
            helper.write_text('exact candidate installer')
            staged = root / 'candidate/source/omarchy/install/stock-4.5.sh'
            staged.parent.mkdir(parents=True)
            staged.write_bytes(helper.read_bytes())
            manifest = {'urls': {raw: 'source/omarchy/install/stock-4.5.sh'},
                        'files': {'source/omarchy/install/stock-4.5.sh': guest.sha(helper)}}
            empty = {'urls': {}, 'files': {}}
            for link in ['omarchy/install/stock-4.5.sh', './omarchy/install/stock-4.5.sh',
                         f'https://github.com/clickety-clacks/scottland/blob/{revision}/omarchy/install/stock-4.5.sh']:
                (root / 'source/README.md').write_text('## Install and upgrade on Omarchy\n\n'
                    '**Stock x86_64 Omarchy 4.5.0-3:** use the [tested script](' + link + ').\n\nOther routes.\n')
                with patch.object(guest, 'ROOT', root), patch.object(guest, 'output', return_value=revision):
                    self.assertEqual(guest.stock_readme_url(manifest, empty), raw)
                    manifest['files']['source/omarchy/install/stock-4.5.sh'] = '0' * 64
                    with self.assertRaisesRegex(ValueError, 'exact candidate helper'):
                        guest.stock_readme_url(manifest, empty)
                    manifest['files']['source/omarchy/install/stock-4.5.sh'] = guest.sha(helper)

    def test_missing_or_failed_routes_do_not_pass(self):
        self.assertEqual(vm.overall([]), 'incomplete')
        self.assertEqual(vm.overall([{'route': 'github', 'status': 'pass'}]), 'incomplete')
        rows = [{'route': r, 'status': 'pass'} for r in vm.ROUTES]
        self.assertEqual(vm.overall(rows), 'pass')
        rows[0]['status'] = 'fail'
        self.assertEqual(vm.overall(rows), 'fail')
        rows[0]['status'] = 'skipped'
        self.assertEqual(vm.overall(rows), 'fail')

    def test_changed_fixture_bytes_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'package').write_text('original')
            data = {'files': {'package': vm.digest(root / 'package')}, 'packages': [], 'urls': {}}
            (root / 'manifest.json').write_text(json.dumps(data))
            vm.manifest(root)
            (root / 'package').write_text('substituted')
            with self.assertRaisesRegex(ValueError, 'digest mismatch'):
                vm.manifest(root)

    def test_unsigned_package_input_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'package').write_text('package')
            data = {'files': {'package': vm.digest(root / 'package')}, 'packages': ['package'], 'urls': {}}
            (root / 'manifest.json').write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'detached signature'):
                vm.manifest(root)

    def test_receipt_without_publication_identity_is_incomplete(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            (out / 'result.json').write_text('{}')
            report = {'status': 'pass', 'source_sha': 'a' * 40, 'routes': []}
            receipt = vm.receipt(report, out)
            self.assertEqual(receipt['status'], 'incomplete')
            self.assertFalse(receipt['publication_identity_bound'])

    def test_receipt_uses_observed_package_source_and_final_route_names(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            (out / 'result.json').write_text('{}')
            report = {'status': 'pass', 'source_sha': 'a' * 40,
                      'inputs': {'candidate': {'package_source_sha': 'b' * 40}},
                      'routes': [{'route': r, 'status': 'pass', 'fresh_overlay': True,
                                  'omarchy_version': '4.5.0-3', 'wayfire_version': '0.11.0-1'}
                                 for r in vm.ROUTES]}
            receipt = vm.receipt(report, out)
            self.assertEqual(receipt['candidate']['scottland_commit'], 'b' * 40)
            self.assertEqual(receipt['candidate']['installer_commit'], 'a' * 40)
            self.assertEqual(receipt['vm']['omarchy_version'], '4.5.0-3')
            self.assertEqual(set(receipt['routes']),
                             {'readme', 'one_line_installer', 'github_pacman_u', 'add_plugin'})


if __name__ == '__main__':
    unittest.main()
