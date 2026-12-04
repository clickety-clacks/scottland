#!/usr/bin/env python3
"""Contract failures must not become a passing release result."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

spec = importlib.util.spec_from_file_location('vm_release', Path(__file__).with_name('omarchy-vm-release-check.py'))
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)
guest_spec = importlib.util.spec_from_file_location('vm_guest', Path(__file__).with_name('omarchy-vm-guest.py'))
guest = importlib.util.module_from_spec(guest_spec)
guest_spec.loader.exec_module(guest)


class ContractTests(unittest.TestCase):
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
