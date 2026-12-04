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
        self.source_commit = "a" * 40
        self.source_tree = "b" * 40
        self.assets = {}
        packages = []
        for name in sorted(publisher.PACKAGES):
            filename = f"{name}-0.4.16-1-x86_64.pkg.tar.zst"
            target = self.payload / filename
            target.write_text(name)
            self.assets[filename] = publisher.digest(target)
            packages.append({
                "name": name, "filename": filename, "sha256": self.assets[filename],
                "source_revision": f"release; commit:{self.source_commit}; tree:{self.source_tree}; ",
            })
        (self.root / "manifest.json").write_text(json.dumps({"packages": packages}))
        (self.root / "SIGNATURES.json").write_text("synthetic test receipt")
        self.report = self.root / "report.json"
        self.data = {
            "manifest_sha256": publisher.digest(self.root / "manifest.json"),
            "signature_receipt_sha256": publisher.digest(self.root / "SIGNATURES.json"),
            "scottland_source_commit": self.source_commit,
            "architecture": "x86_64", "omarchy_package": "4.5.0-3",
            "routes": {route: {"status": "passed", "session_started": True} for route in publisher.ROUTES},
        }

    def write_report(self):
        self.report.write_text(json.dumps(self.data))

    def fake_github(self, *args):
        if args[0] == "api":
            return self.source_tree + "\n"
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

    def test_failed_route_never_contacts_github(self):
        self.data["routes"]["add-plugin"]["session_started"] = False
        self.write_report()
        with patch.object(publisher, "gh") as gh:
            with self.assertRaisesRegex(ValueError, "did not start.*add-plugin"):
                publisher.publish("v0.4.16", self.root, self.report)
            gh.assert_not_called()

    def test_wrong_signed_transfer_never_contacts_github(self):
        self.data["signature_receipt_sha256"] = "c" * 64
        self.write_report()
        with patch.object(publisher, "gh") as gh:
            with self.assertRaisesRegex(ValueError, "different signed transfer"):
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
