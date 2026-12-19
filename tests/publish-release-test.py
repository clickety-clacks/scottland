#!/usr/bin/env python3
"""The publisher must leave drafts alone until the VM and staged assets agree."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "publish_release", ROOT / "packaging/arch/publish-release.py"
)
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)


class PublishReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.payload = self.root / "payload"
        self.payload.mkdir()
        signatures_dir = self.root / "signatures"
        signatures_dir.mkdir()
        self.module_sha = "d" * 64
        mocked_module = patch.object(publisher, "module_digest", return_value=self.module_sha)
        mocked_module.start()
        self.addCleanup(mocked_module.stop)
        self.source_commit = "a" * 40
        self.source_tree = "b" * 40
        self.assets = {}
        packages = []
        signatures = []
        rows = []
        for name in sorted(publisher.PACKAGES):
            filename = f"{name}-0.4.16-1-x86_64.pkg.tar.zst"
            target = self.payload / filename
            target.write_text(name)
            self.assets[filename] = publisher.digest(target)
            signature = signatures_dir / (filename + ".sig")
            signature.write_text("signature " + name)
            signature_sha = publisher.digest(signature)
            signatures.append({"filename": filename, "payload_sha256": self.assets[filename],
                               "signature_sha256": signature_sha})
            rows.append({"package": name, "version": "0.4.16-1", "architecture": "x86_64",
                         "archive_sha256": self.assets[filename], "signature_sha256": signature_sha})
            packages.append({
                "name": name, "filename": filename, "sha256": self.assets[filename],
                "version": "0.4.16-1", "architecture": "x86_64",
                "source_revision": f"Scottland tag:v0.4.16-rc1 (resolved {self.source_commit})",
            })
        (self.root / "manifest.json").write_text(json.dumps({"packages": packages}))
        manifest_sha = publisher.digest(self.root / "manifest.json")
        (self.root / "SIGNATURES.json").write_text(json.dumps(
            {"manifest_sha256": manifest_sha, "signatures": signatures}
        ))
        self.report = self.root / "report.json"
        self.data = {
            "schema": "scottland.omarchy-install.v1",
            "candidate": {"scottland_commit": self.source_commit, "scottland_tag": "v0.4.16-rc1",
                          "release_id": "test"},
            "vm": {"architecture": "x86_64", "omarchy_version": "4.5.0-3",
                   "wayfire_version": "0.11.0-1", "image_sha256": "e" * 64},
            "payloads": {
                "gooarchy-signed-repo": {
                    "manifest_sha256": manifest_sha,
                    "signature_receipt_sha256": publisher.digest(self.root / "SIGNATURES.json"),
                    "archives": rows,
                },
                "scottland-github": [{k: v for k, v in row.items() if k != "signature_sha256"} for row in rows],
            },
            "routes": {route: {"result": "pass", "install_evidence": {"sha256": "a" * 64},
                               "desktop_evidence": {"sha256": "b" * 64},
                               "installed_packages": [row.copy() for row in rows],
                               "loaded_core_sha256": self.module_sha,
                               "adapter_version": "0.4.16-1"} for route in publisher.ROUTES},
            "run_evidence": {"sha256": "f" * 64},
        }

    def write_report(self):
        self.report.write_text(json.dumps(self.data))

    def fake_github(self, *args):
        if args[0] == "api":
            return json.dumps({
                "sha": self.source_commit if args[1].endswith("-rc1") else "c" * 40,
                "commit": {"tree": {"sha": self.source_tree}},
            })
        if args[:2] == ("release", "view"):
            return json.dumps({
                "isDraft": True, "isPrerelease": False,
                "assets": [{"name": name} for name in self.assets],
            })
        if args[:2] == ("release", "download"):
            directory = Path(args[args.index("--dir") + 1])
            for name in self.assets:
                (directory / name).write_bytes((self.payload / name).read_bytes())
            if self.corrupt_draft:
                (directory / next(iter(self.assets))).write_text("different draft bytes")
            sums = "".join(f"{sha256}  {name}\n" for name, sha256 in self.assets.items())
            (directory / "SHA256SUMS").write_text(sums)
            return ""
        if args[:2] == ("release", "edit"):
            return "synthetic publish success"
        self.fail(f"unexpected GitHub command: {args}")

    def test_gooarchy_only_receipt_never_contacts_github(self):
        del self.data["payloads"]["scottland-github"]
        self.write_report()
        with patch.object(publisher, "gh") as gh:
            with self.assertRaisesRegex(ValueError, "does not bind the intended GitHub draft"):
                publisher.publish("v0.4.16", self.root, self.report)
            gh.assert_not_called()

    def test_missing_receipt_or_route_never_contacts_github(self):
        with patch.object(publisher, "gh") as gh:
            with self.assertRaises(FileNotFoundError):
                publisher.publish("v0.4.16", self.root, self.report)
            del self.data["routes"]["add_plugin"]
            self.write_report()
            with self.assertRaisesRegex(ValueError, "all four"):
                publisher.publish("v0.4.16", self.root, self.report)
            gh.assert_not_called()

    def test_stale_tested_tag_or_different_final_tree_stays_a_draft(self):
        self.write_report()
        good = {"sha": self.source_commit, "commit": {"tree": {"sha": self.source_tree}}}
        wrong_commit = {**good, "sha": "0" * 40}
        wrong_tree = {**good, "commit": {"tree": {"sha": "0" * 40}}}
        for responses, message in (
            ([wrong_commit], "tested tag no longer resolves"),
            ([good, wrong_tree], "release tag source tree differs"),
        ):
            with self.subTest(message=message):
                with patch.object(publisher, "gh", side_effect=map(json.dumps, responses)) as gh:
                    with self.assertRaisesRegex(ValueError, message):
                        publisher.publish("v0.4.16", self.root, self.report)
                    self.assertTrue(all(call.args[0] == "api" for call in gh.mock_calls))

    def test_failed_route_never_contacts_github(self):
        self.data["routes"]["add_plugin"]["result"] = "fail"
        self.write_report()
        with patch.object(publisher, "gh") as gh:
            with self.assertRaisesRegex(ValueError, "did not start.*add_plugin"):
                publisher.publish("v0.4.16", self.root, self.report)
            gh.assert_not_called()

    def test_incomplete_producer_receipt_never_contacts_github(self):
        self.data.update(status="incomplete", publication_identity_bound=False)
        self.write_report()
        with patch.object(publisher, "gh") as gh:
            with self.assertRaisesRegex(ValueError, "incomplete"):
                publisher.publish("v0.4.16", self.root, self.report)
            gh.assert_not_called()

    def test_wrong_signed_transfer_never_contacts_github(self):
        self.data["payloads"]["gooarchy-signed-repo"]["signature_receipt_sha256"] = "c" * 64
        self.write_report()
        with patch.object(publisher, "gh") as gh:
            with self.assertRaisesRegex(ValueError, "different signed transfer"):
                publisher.publish("v0.4.16", self.root, self.report)
            gh.assert_not_called()

    def test_wrong_loaded_core_or_installed_archive_never_contacts_github(self):
        route = self.data["routes"]["readme"]
        for change, message in (
            ({"loaded_core_sha256": "0" * 64}, "running Core"),
            ({"installed_packages": route["installed_packages"][1:]}, "installed archives"),
        ):
            with self.subTest(change=change), patch.dict(route, change):
                self.write_report()
                with patch.object(publisher, "gh") as gh:
                    with self.assertRaisesRegex(ValueError, message):
                        publisher.publish("v0.4.16", self.root, self.report)
                    gh.assert_not_called()

    def test_mismatched_draft_package_stays_a_draft(self):
        self.write_report()
        self.corrupt_draft = True
        with patch.object(publisher, "gh", side_effect=self.fake_github) as gh:
            with self.assertRaisesRegex(ValueError, "draft asset differs"):
                publisher.publish("v0.4.16", self.root, self.report)
            self.assertFalse(any(call.args[:2] == ("release", "edit") for call in gh.mock_calls))

    def test_matching_vm_and_draft_allow_publication(self):
        self.write_report()
        self.corrupt_draft = False
        with patch.object(publisher, "gh", side_effect=self.fake_github) as gh:
            publisher.publish("v0.4.16", self.root, self.report)
            gh.assert_called_with("release", "edit", "v0.4.16", "--repo", publisher.REPO,
                                  "--draft=false", "--latest")


if __name__ == "__main__":
    unittest.main()
