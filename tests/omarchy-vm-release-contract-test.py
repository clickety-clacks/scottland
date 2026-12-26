#!/usr/bin/env python3
"""Contract failures must not become a passing release result."""
import importlib.util
import json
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

    def test_black_capture_expires_without_becoming_a_pass(self):
        black = self.png([bytes(96 * 3)])
        now = [0.0]
        def pause(seconds):
            now[0] += seconds
        capture = Mock(return_value=black)
        with self.assertRaisesRegex(ValueError, 'not visibly rendered.*pattern absent'):
            guest.wait_for_rendered_capture(capture, .5, clock=lambda: now[0], pause=pause)
        self.assertEqual(capture.call_count, 2)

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
