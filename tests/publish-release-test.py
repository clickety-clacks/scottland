#!/usr/bin/env python3
"""The publisher must leave drafts alone until the VM and staged assets agree."""
import importlib.util
import io
import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging/arch"))
SPEC = importlib.util.spec_from_file_location(
    "publish_release", ROOT / "packaging/arch/publish-release.py"
)
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)
import customer_boundary


class PublishReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        keyring = tempfile.TemporaryDirectory()
        cls.addClassCleanup(keyring.cleanup)
        cls.gpg = ["gpg", "--homedir", keyring.name, "--batch", "--pinentry-mode", "loopback", "--passphrase", ""]
        subprocess.run([*cls.gpg, "--quick-generate-key", "Release fixture signing key",
                        "ed25519", "sign", "0"], check=True, capture_output=True)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.payload = self.root / "payload"
        self.payload.mkdir()
        (self.root / "signatures").mkdir()
        self.build_packages()
        self.corrupt_draft = False
        self.body = "Run `scottland-check-fixture --list`."
        arch = patch.object(customer_boundary, "arch_inventory", return_value=(
            {"usr/bin/sh": "bash", "usr/bin/du": "coreutils", "usr/bin/python3": "python"}, {}, {"bash": "5.2", "coreutils": "9.0"},
        ))
        arch.start()
        self.addCleanup(arch.stop)
        registry = patch.object(customer_boundary, "arch_command_provider", return_value=None)
        registry.start()
        self.addCleanup(registry.stop)
        network = patch.object(customer_boundary, "fetch", side_effect=self.anonymous_public_fixture)
        network.start()
        self.addCleanup(network.stop)

    @staticmethod
    def anonymous_public_fixture(url):
        if url == "https://raw.githubusercontent.com/WayfireWM/wayfire/v0.11.0/src/main.cpp":
            return b"Usage: wayfire -c, --config CONFIG"
        if url == "https://man.archlinux.org/man/du.1.en.txt":
            return b"Usage: du -s, --summarize -h, --human-readable"
        if url == "https://haikarainen.github.io/light/":
            raise HTTPError(url, 404, "Not Found", {}, None)
        if url.startswith("https://github.com/clickety-clacks/scottland/blob/"):
            return b"A public source file is reachable without authentication."
        if url == "https://github.com/clickety-clacks/scottland":
            return b"Public package home page."
        raise PermissionError("anonymous reader cannot open the link")

    def build_packages(self, name="scottland", extra=None, extras=None):
        self.source_commit = "a" * 40
        self.source_tree = "b" * 40
        self.assets = {}
        packages = []
        signatures = []
        rows = []
        for package in sorted(publisher.PACKAGES | {"companion"}):
            filename = f"{package}-0.4.16-1-x86_64.pkg.tar.zst"
            target = self.payload / filename
            files = {
                ".PKGINFO": (f"pkgname = {package}\npkgver = 0.4.16-1\n"
                             "url = https://github.com/clickety-clacks/scottland\n", 0o644),
                ".BUILDINFO": ("format = 2\nbuilddir = /build/fixture/src\n"
                               "startdir = /build/fixture\n", 0o644),
                ".MTREE": ("#mtree\n./usr type=dir\n", 0o644),
            }
            if package == "scottland":
                files[".PKGINFO"] = (files[".PKGINFO"][0] + "depend = wayfire=0.11.0\n"
                                     "depend = companion\n", 0o644)
                files.update({
                    publisher.CORE_MODULE: ("native module fixture", 0o644),
                    "usr/bin/scottland-check-fixture": (
                        "#!/bin/sh\nprintf 'Usage: scottland-check-fixture --list\\n'\n"
                        'directory="${XDG_RUNTIME_DIR}/scottland"\n'
                        'touch "$directory/wayfire.ini"\n', 0o755
                    ),
                    "usr/share/scottland/skills/guide/SKILL.md": (
                        "---\nname: guide\n---\n", 0o644
                    ),
                    "usr/share/scottland/guide.md": (
                        "Run `scottland-check-fixture --list`. Read the `guide` skill.\n"
                        "[Guide](skills/guide/SKILL.md)\n"
                        "Run `wayfire --config /usr/share/companion/example.conf`.\n"
                        "Read this guide in `Scottland`; ssh shells can read it too.\n"
                        "See `$XDG_RUNTIME_DIR/scottland/wayfire.ini`.\n"
                        "\n```bash\ndu -sh \"$XDG_RUNTIME_DIR\"/scottland/*\n```\n", 0o644
                    ),
                })
            if package == "scottland-omarchy":
                files[".PKGINFO"] = (files[".PKGINFO"][0] + "depend = scottland=0.4.16-1\n", 0o644)
                files.update({
                    "usr/lib/scottland/libexec/scottland-omarchy-fixture": (
                        '#!/usr/bin/python3\n'
                        'settings = str(Path(os.environ.get("XDG_CONFIG_HOME", Path.home()/".config"))'
                        '/"scottland/fixture.ini")\n'
                        'PACKAGE_DIRS = ["/usr/share/scottland/widgets"]\n', 0o755,
                    ),
                    "usr/share/scottland/skills/scottland-omarchy/SKILL.md": (
                        "The adapter reads `~/.config/scottland/fixture.ini`.\n"
                        "Use `$XDG_RUNTIME_DIR/scottland/wayfire.ini`.\n"
                        "Widget packages may place files in `/usr/share/scottland/widgets`.\n", 0o644,
                    ),
                    "usr/share/polkit-1/actions/org.fixture.policy": (
                        "<!DOCTYPE policyconfig PUBLIC \"-//Example//EN\"\n"
                        " \"https://fixture.invalid/schema.dtd\">\n"
                        "<policyconfig/>\n", 0o644,
                    ),
                })
            if package == "scottland-sunlight":
                files["usr/lib/systemd/user/fixture-companion.service"] = ("[Service]\n", 0o644)
                files["usr/share/scottland/sunlight/default.conf"] = (
                    "# Public project information https://github.com/clickety-clacks/scottland\n"
                    "enabled = true\n", 0o644,
                )
            if package == "companion":
                files["usr/share/companion/example.conf"] = ("enabled = true\n", 0o644)
            if package == name and extra:
                files.update(extra)
            files.update((extras or {}).get(package, {}))
            with tempfile.TemporaryFile() as raw:
                with tarfile.open(fileobj=raw, mode="w") as archive:
                    for path, (content, mode) in files.items():
                        member = tarfile.TarInfo(path)
                        if mode == tarfile.SYMTYPE:
                            member.type = mode
                            member.linkname = content
                            archive.addfile(member)
                            continue
                        data = content.encode() if isinstance(content, str) else content
                        member.size = len(data)
                        member.mode = mode
                        archive.addfile(member, io.BytesIO(data))
                raw.seek(0)
                with target.open("wb") as compressed:
                    subprocess.run(["zstd", "-q"], stdin=raw, stdout=compressed, check=True)
            self.assets[filename] = publisher.digest(target)
            signature = self.root / "signatures" / (filename + ".sig")
            signature.unlink(missing_ok=True)
            subprocess.run([*self.gpg, "--detach-sign", "--output", str(signature), str(target)],
                           check=True, capture_output=True)
            subprocess.run([*self.gpg, "--verify", str(signature), str(target)], check=True, capture_output=True)
            if package == "scottland":
                self.module_sha = publisher.module_digest(target)
            signature_sha = publisher.digest(signature)
            signatures.append({"filename": filename, "payload_sha256": self.assets[filename],
                               "signature_sha256": signature_sha})
            if package in publisher.PACKAGES:
                rows.append({"package": package, "version": "0.4.16-1", "architecture": "x86_64",
                             "archive_sha256": self.assets[filename], "signature_sha256": signature_sha})
            packages.append({
                "name": package, "filename": filename, "sha256": self.assets[filename],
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
                "isDraft": True, "isPrerelease": False, "body": self.body,
                "assets": [{"name": asset} for name in self.assets for asset in (name, name + ".sig")],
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
            self.assertEqual(Path(args[args.index("--notes-file") + 1]).read_text(), self.body)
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
            self.assertEqual(gh.call_args.args[:-1], ("release", "edit", "v0.4.16", "--repo",
                             publisher.REPO, "--draft=false", "--latest", "--notes-file"))
        receipt = json.loads((self.root / "CHECK-A.json").read_text())
        self.assertEqual(receipt["status"], "pass")
        self.assertEqual(set(receipt["archives"]), set(self.assets.values()))
        self.assertEqual(receipt["source_commit"], "c" * 40)
        self.assertEqual(receipt["checker"]["sha256"], publisher.digest(Path(customer_boundary.__file__)))
        self.assertFalse(receipt["release_body"]["reusable"])
        core = next(row for row in receipt["archives"].values() if row["package"] == "scottland")
        self.assertEqual(core["version"], "0.4.16-1")
        self.assertIn(".PKGINFO", core["covered_paths"])
        self.assertNotIn(".BUILDINFO", core["covered_paths"])
        self.assertIn("usr/share/scottland/guide.md", core["covered_paths"])
        with subprocess.Popen(["tar", "-xOf", str(self.payload / core["filename"]), "usr/share/scottland/guide.md"],
                              stdout=subprocess.PIPE) as extract:
            self.assertEqual(hashlib.file_digest(extract.stdout, "sha256").hexdigest(),
                             core["covered_paths"]["usr/share/scottland/guide.md"])
            self.assertEqual(extract.wait(), 0)
        sources = core["resolution_context"]["public_sources"]
        proof = sources["https://raw.githubusercontent.com/WayfireWM/wayfire/v0.11.0/src/main.cpp"]
        self.assertEqual(proof["tag"], "v0.11.0")

    def test_inaccessible_references_keep_signed_draft_private(self):
        bad_path = "/" + "opt/" + "fixture-only/missing.conf"
        internal_id = "wi" + "_" + "d" * 8
        home = "/" + "home/" + "fixture-user/settings.ini"
        url = "https://" + "fixture.invalid/" + "notes"
        doc = "usr/share/doc/companion/newly-shipped.md"
        cases = (
            (doc, "Run `obsolete-tool --list`.", "obsolete-tool"),
            (doc, "Run `scottland-check-fixture --removed-option`.", "--removed-option"),
            (doc, "Run `wayfire --removed-dependency-option`.", "--removed-dependency-option"),
            ("usr/share/example/defaults.ini", f"source = {bad_path}", bad_path),
            (doc, f"Read `{home}`.", home),
            (doc, "Read the `missing-guide` skill.", "missing-guide"),
            (doc, f"Release tracking record {internal_id}.", internal_id),
            (doc, f"[Notes]({url})", url),
            (".INSTALL", "\necho \"Run 'obsolete-install-tool' after upgrading\"\n", "obsolete-install-tool"),
            (doc, "Run `ssh " + "fixture-machine`.", "fixture-machine"),
        )
        for file, content, reference in cases:
            with self.subTest(reference=reference):
                self.build_packages("scottland" if reference == "--removed-dependency-option" else "companion",
                                    {file: (content, 0o644)})
                self.write_report()
                with patch.object(publisher, "gh", side_effect=self.fake_github) as gh:
                    with self.assertRaises(ValueError) as error:
                        publisher.publish("v0.4.16", self.root, self.report)
                    self.assertIn(file, str(error.exception))
                    self.assertIn(reference, str(error.exception))
                    self.assertFalse(any(call.args[:2] == ("release", "edit") for call in gh.mock_calls))

    def test_bare_machine_names_keep_signed_draft_private(self):
        # Synthetic name only; its digest stands in for the shared inventory.
        name = "quorbiflex"
        # Check A sees customer text in plain shipped docs, shipped agent
        # skills and the release notes of the draft.
        locations = (
            ("companion", "usr/share/doc/companion/setup.txt"),
            ("scottland", "usr/share/scottland/skills/handoff/SKILL.md"),
            (None, "release body"),
        )
        cases = (
            ("bare name", f"Bring this guide to {name}.", name, False),
            ("mixed case", f"Bring this guide to {name.title()}.", name.title(), False),
            ("markdown emphasis", f"Open the **{name.upper()}** console.", name.upper(), False),
            ("digit separator", f"Bring this guide to {name}2.", name, False),
            ("underscore separator", f"Bring this guide to {name}_backup.", name, False),
            ("substring", f"Review the pre{name} notes.", f"pre{name}", True),
            ("ordinary prose", "Bring this guide to the workshop.", "workshop", True),
        )
        digest = hashlib.sha256(name.encode()).hexdigest()
        default_body = self.body
        with patch.object(customer_boundary, "PRIVATE_MACHINE_NAME_DIGESTS", {digest}):
            for package, file in locations:
                for case, text, reference, valid in cases:
                    with self.subTest(file=file, case=case):
                        if package:
                            self.body = default_body
                            self.build_packages(package, {file: (text + "\n", 0o644)})
                        else:
                            self.body = text
                            self.build_packages()
                        self.write_report()
                        with patch.object(publisher, "gh", side_effect=self.fake_github) as gh:
                            if valid:
                                publisher.publish("v0.4.16", self.root, self.report)
                            else:
                                with self.assertRaisesRegex(ValueError, "Check A failed") as error:
                                    publisher.publish("v0.4.16", self.root, self.report)
                                self.assertIn(f"{file}:1:", str(error.exception))
                            self.assertEqual(any(call.args[:2] == ("release", "edit") for call in gh.mock_calls), valid)
                        receipt = json.loads((self.root / "CHECK-A.json").read_text())
                        sections = [*receipt["archives"].values(), receipt["release_body"]]
                        findings = [finding for section in sections for finding in section["findings"]]
                        self.assertEqual(findings, [] if valid else [{
                            "file": file, "line": 1, "reference": reference,
                            "reason": "internal machine name in customer text",
                        }])
                        self.assertEqual(receipt["status"], "pass" if valid else "fail")

    def test_helper_usage_resolves_only_when_the_program_is_shipped(self):
        helper = "usr/lib/companion/refresh_fixture.py"
        for name in ("refresh-fixture", "missing-refresh-fixture"):
            with self.subTest(name=name):
                self.build_packages("companion", {
                    "usr/lib/companion/refresh-fixture": ("#!/bin/sh\n", 0o755),
                    helper: (f'print("usage: {name}")\n', 0o644),
                })
                self.assert_release_reference(helper, name, valid=name == "refresh-fixture")

    def test_public_native_entry_point_supplies_its_own_dispatch(self):
        config = "usr/share/scottland/defaults.ini"
        for subcommand in ("transparency", "private-only"):
            with self.subTest(subcommand=subcommand):
                reference = f"scottland-ctl {subcommand} toggle"
                self.build_packages(extra={
                    ".INSTALL": ("/usr/lib/scottland/tools/base/scottland-source adopt\n", 0o644),
                    "usr/bin/scottland-ctl": (
                        "/usr/lib/scottland/tools/current/bin/scottland-ctl", tarfile.SYMTYPE
                    ),
                    "usr/lib/scottland/libexec/scottland-ctl": (
                        '#!/bin/sh\nprintf "usage: scottland-ctl private-only toggle\\n"\n', 0o755
                    ),
                    "usr/lib/scottland/tools/base/scottland-ctl": (
                        b"\x7fELF\0another-literalusage: scottland-ctl [COMMAND] [ARGS...]\n\n"
                        b"Settings and window commands:\n"
                        b"  windows [--json]      list windows\n"
                        b"  transparency toggle  toggle transparency\n\n"
                        b"Session commands:\n"
                        b"  lock                  lock the session\n"
                        b"\0another-literalusage: scottland-ctl transparency toggle | status [window-id]\0", 0o755
                    ),
                    config: (f"command_transparency = {reference}\n", 0o644),
                })
                self.assert_release_reference(config, reference, valid=subcommand == "transparency",
                                              reason="absent from packaged command dispatch")

    def test_rc8_signed_draft_publishes_only_with_real_references(self):
        # The rc8 draft failed Check A on two text problems and two checker
        # false positives. The repaired draft publishes; each repaired class
        # keeps a planted-bad counterpart that leaves the draft private.
        skill = "usr/share/scottland/agents/skills/scottland/operating.md"
        config = "usr/share/scottland/scottland.ini"
        flavorings = "usr/lib/gooarchy-flavorings/"
        helper = flavorings + "gooarchy_theme_refresh.py"
        sibling = flavorings + "gooarchy-theme-refresh"
        readme = "https://github.com/clickety-clacks/scottland"
        toggle = "scottland-ctl transparency toggle"
        dev_path = "~/.local/share/scottland/" + "releases/"
        fixed_text = (
            "Follow the install and upgrade instructions in the Scottland README\n"
            f"({readme}) for the current published tag.\n\n"
            "To check whether a running session predates the installed build: compare the compositor's start\n"
            "time (`ps -o lstart= -C wayfire`) with the package's install date.\n"
        )
        rc8_fragment = fixed_text.replace(f"({readme})", f"({readme}#readme)")
        rc8_dev_path = fixed_text.replace(
            "with the package's install date.\n",
            "with when the build was installed (the package's install date, or\n"
            f"in dev mode the snapshot's time: `ls -l --time-style=full-iso {dev_path}`).\n",
        )

        def ctl(tables):
            return (b"\x7fELF\0another-literalusage: scottland-ctl [COMMAND] [ARGS...]\n\n"
                    b"Settings and window commands:\n" + tables + b"\n"
                    b"Session commands:\n"
                    b"  lock                  lock the session\n\0")

        listed = b"  windows [--json]      list windows\n  transparency toggle  toggle transparency\n"
        unlisted = b"  windows [--json]      list windows\n"
        helper_text = ('import sys\nif len(sys.argv) > 1:\n'
                       '    sys.exit("usage: gooarchy-theme-refresh")\n')

        def draft(text=fixed_text, tables=listed, ship_sibling=True):
            omarchy = {helper: (helper_text, 0o644)}
            if ship_sibling:
                omarchy[sibling] = ("#!/bin/sh\nexec python3 /" + helper + ' "$@"\n', 0o755)
            self.build_packages(extras={
                "scottland": {
                    skill: (text, 0o644),
                    "usr/bin/scottland-ctl": (ctl(tables), 0o755),
                    config: (f"command_transparency = {toggle}\n", 0o644),
                },
                "scottland-omarchy": omarchy,
            })

        def public_get(url):
            if url == "https://man.archlinux.org/man/ps.1.en.txt":
                return b"Usage: ps -o format -C cmdlist"
            if url == "https://man.archlinux.org/man/ls.1.en.txt":
                return b"Usage: ls -l --time-style=TIME_STYLE"
            return self.anonymous_public_fixture(url)

        inventory = ({"usr/bin/sh": "bash", "usr/bin/du": "coreutils", "usr/bin/ls": "coreutils",
                      "usr/bin/python3": "python", "usr/bin/ps": "procps-ng"},
                     {}, {"bash": "5.2", "coreutils": "9.0", "python": "3.13", "procps-ng": "4.0"})
        cases = (
            ("repaired rc8 draft", {}, set()),
            ("helper names a program the package lacks", {"ship_sibling": False},
             {(helper, "gooarchy-theme-refresh", "")}),
            ("native binary does not list the subcommand", {"tables": unlisted},
             {(config, toggle, "absent from packaged command dispatch")}),
            ("rc8 README fragment reintroduced", {"text": rc8_fragment},
             {(skill, readme + "#readme", "fragment is absent from the public page")}),
            ("rc8 development path reintroduced", {"text": rc8_dev_path},
             {(skill, dev_path.rstrip("/"), "")}),
        )
        for case, change, expected in cases:
            with self.subTest(case=case):
                draft(**change)
                self.write_report()
                with patch.object(publisher, "gh", side_effect=self.fake_github) as gh, \
                     patch.object(customer_boundary, "fetch", side_effect=public_get), \
                     patch.object(customer_boundary, "arch_inventory", return_value=inventory):
                    if expected:
                        with self.assertRaisesRegex(ValueError, "Check A failed"):
                            publisher.publish("v0.4.16", self.root, self.report)
                    else:
                        publisher.publish("v0.4.16", self.root, self.report)
                    self.assertEqual(any(call.args[:2] == ("release", "edit") for call in gh.mock_calls),
                                     not expected)
                receipt = json.loads((self.root / "CHECK-A.json").read_text())
                findings = [row for archive in receipt["archives"].values() for row in archive["findings"]]
                self.assertEqual({(row["file"], row["reference"]) for row in findings},
                                 {(file, reference) for file, reference, _ in expected})
                for file, reference, reason in expected:
                    row = next(row for row in findings if (row["file"], row["reference"]) == (file, reference))
                    self.assertIn(reason, row["reason"])
                if not expected:
                    resolved = {(row["file"], row["reference"])
                                for archive in receipt["archives"].values() for row in archive["resolved"]}
                    self.assertLessEqual({(helper, "gooarchy-theme-refresh"), (config, toggle),
                                          (skill, readme)}, resolved)

    def assert_release_reference(self, file, reference, *, valid, reason=""):
        self.write_report()
        with patch.object(publisher, "gh", side_effect=self.fake_github) as gh:
            if valid:
                publisher.publish("v0.4.16", self.root, self.report)
            else:
                with self.assertRaisesRegex(ValueError, "Check A failed"):
                    publisher.publish("v0.4.16", self.root, self.report)
            self.assertEqual(any(call.args[:2] == ("release", "edit") for call in gh.mock_calls), valid)
        receipt = json.loads((self.root / "CHECK-A.json").read_text())
        outcome = "resolved" if valid else "findings"
        matches = [row for archive in receipt["archives"].values() for row in archive[outcome]
                   if (row["file"], row["reference"]) == (file, reference)]
        self.assertEqual(len(matches), 1)
        if reason and not valid:
            self.assertIn(reason, matches[0]["reason"])

    def test_rc7_reference_classes_keep_signed_draft_private(self):
        skill = "usr/share/scottland/agents/skills/scottland/operating.md"
        config = "usr/share/scottland/scottland.ini"
        dead_url = "https://haikarainen.github.io/light/"
        self.build_packages(extra={
            skill: (
                "Read `README.md` for install instructions.\n"
                "Run `make dev-install`, `make dev-uninstall`, `make plugin` or `make test-hooks`.\n"
                "```bash\nSCOTTLAND_HEADLESS_DIR=OLD/build/test tests/reload-rehearsal-test.sh OLD\n```\n"
                "Then use `tests/headless.sh`.\n", 0o644,
            ),
            config: (f"# Legacy command documentation: {dead_url}\n", 0o644),
        })
        self.write_report()
        with patch.object(publisher, "gh", side_effect=self.fake_github) as gh:
            with self.assertRaisesRegex(ValueError, "Check A failed"):
                publisher.publish("v0.4.16", self.root, self.report)
            self.assertFalse(any(call.args[:2] == ("release", "edit") for call in gh.mock_calls))
        receipt = json.loads((self.root / "CHECK-A.json").read_text())
        findings = {(finding["file"], finding["reference"])
                    for row in receipt["archives"].values() for finding in row["findings"]}
        self.assertEqual(findings, {(skill, reference) for reference in (
            "README.md", "make dev-install", "make dev-uninstall", "make plugin", "make test-hooks",
            "tests/headless.sh", "tests/reload-rehearsal-test.sh",
        )} | {(config, dead_url)})

    def test_signed_companion_resolves_runtime_and_public_integrations(self):
        doc = "usr/share/doc/companion/guide.md"
        readme = (
            "It writes `$XDG_RUNTIME_DIR/native.sock` and "
            "`~/.local/state/fixture-runtime/names.json`.\n"
            "Settings live in `~/.config/fixture-runtime/config.toml`.\n"
            "Read `~/.claude/settings.json` and run `claude --resume`.\n"
            "It never reads or writes `config.toml`.\n"
            "The optional package carries `fixture-companion.service`.\n"
            "```sh\n"
            "ver=1.2.3\n"
            'base="https://github.com/clickety-clacks/scottland/releases/download/v${ver}"\n'
            'curl -fsSL "$base/archive.tar.gz"\n'
            'export PATH="$HOME/.local/bin:$PATH"\n'
            "cargo build --locked\n"
            "widget-extra\n"
            "```\n"
        )
        runtime = (b"\x7fELF\0XDG_RUNTIME_DIRnative.sock\0.localnames.json\0A message with a word n in it\0"
                   b"$XDG_CONFIG_HOME/fixture-runtime/config.toml\0")
        source = b'root.join("native.sock"); root.join("fixture-runtime").join("names.json");'
        source_archive = io.BytesIO()
        with tarfile.open(fileobj=source_archive, mode="w:gz") as archive:
            member = tarfile.TarInfo("scottland-0.4.16/src/runtime.rs")
            member.size = len(source)
            archive.addfile(member, io.BytesIO(source))

        def public_get(url):
            responses = {
                "https://codeload.github.com/clickety-clacks/scottland/tar.gz/refs/tags/v0.4.16":
                    source_archive.getvalue(),
                "https://code.claude.com/docs/en/cli-reference.md": b"Usage: claude --resume",
                "https://code.claude.com/docs/en/settings.md": b"User settings: ~/.claude/settings.json",
                "https://github.com/clickety-clacks/scottland/releases/download/v1.2.3/archive.tar.gz": b"asset",
                "https://specifications.freedesktop.org/basedir-spec/latest/": b"XDG user directories",
                "https://man.archlinux.org/man/cargo-build.1.en.txt": b"Usage: cargo build --locked",
                "https://aur.archlinux.org/cgit/aur.git/plain/PKGBUILD?h=widget-extras-bin": (
                    b'pkgver=1.2.3\npkgrel=1\npackage() { install widget-extra "$pkgdir/usr/bin/widget-extra"; }'
                ),
                "https://man.archlinux.org/man/curl.1.en.txt": b"Usage: curl -f -s -S -L",
            }
            return responses[url] if url in responses else self.anonymous_public_fixture(url)

        def archive_index(dependencies):
            files = {"usr/bin/sh": "bash", "usr/bin/du": "coreutils", "usr/bin/python3": "python",
                     "usr/bin/curl": "curl"}
            versions = {"bash": "5.2", "coreutils": "9.0", "python": "3.13", "curl": "8.16"}
            if "rust" in dependencies:
                files["usr/bin/cargo"] = "rust"
                versions["rust"] = "1.90"
            return files, {}, versions

        # Each allowance above keeps a planted-bad counterpart: an internal
        # path phrased as a negation, a private tool that looks like a public
        # or packaged CLI, and an internal name under an allowed home root.
        private_home = "/" + "home/" + "fixture-user/.fixture-ops/keys.json"
        planted = (
            ("Read `$XDG_RUNTIME_DIR/unknown.sock`.\n", "$XDG_RUNTIME_DIR/unknown.sock"),
            ("Read `$XDG_RUNTIME_DIR/native`.\n", "$XDG_RUNTIME_DIR/native"),
            ("Read `$XDG_RUNTIME_DIR/a`.\n", "$XDG_RUNTIME_DIR/a"),
            ("Read `~/.local/state/fixture-runtime/n`.\n", "~/.local/state/fixture-runtime/n"),
            ("Read `~/.local/state/fixture-runtime/names.js`.\n", "~/.local/state/fixture-runtime/names.js"),
            ("Read `~/.config/fixture-runtime/config.to`.\n", "~/.config/fixture-runtime/config.to"),
            (f"It never reads `{private_home}`.\n", private_home),
            ("```sh\nclaude fixture-ops\n```\n", "claude fixture-ops"),
            ("```sh\nfixture-ops\n```\n", "fixture-ops"),
            ("Read `~/.claude/fixture-ops.json`.\n", "~/.claude/fixture-ops.json"),
            ("Read `~/.local/state/fixture-ops/names.json`.\n", "~/.local/state/fixture-ops/names.json"),
        )
        for extra, reference in (("", None), *planted):
            with self.subTest(reference=reference):
                self.build_packages("companion", {
                    ".PKGINFO": ("pkgname = companion\npkgver = 0.4.16-1\n"
                                 "url = https://github.com/clickety-clacks/scottland\n"
                                 "optdepend = widget-extras-bin: optional tool\n", 0o644),
                    "usr/bin/fixture-runtime": (runtime, 0o755),
                    doc: (readme + extra, 0o644),
                })
                self.write_report()
                with patch.object(publisher, "gh", side_effect=self.fake_github) as gh, \
                     patch.object(customer_boundary, "fetch", side_effect=public_get), \
                     patch.object(customer_boundary, "arch_inventory", side_effect=archive_index), \
                     patch.object(customer_boundary, "arch_command_provider",
                                  side_effect=lambda member: "rust" if member == "usr/bin/cargo" else None):
                    if reference:
                        with self.assertRaisesRegex(ValueError, re.escape(reference)):
                            publisher.publish("v0.4.16", self.root, self.report)
                        self.assertFalse(any(call.args[:2] == ("release", "edit") for call in gh.mock_calls))
                    else:
                        publisher.publish("v0.4.16", self.root, self.report)
                receipt = json.loads((self.root / "CHECK-A.json").read_text())
                companion = next(row for row in receipt["archives"].values() if row["package"] == "companion")
                self.assertEqual([finding["reference"] for finding in companion["findings"]],
                                 [reference] if reference else [])
                versions = companion["resolution_context"]["dependency_versions"]
                self.assertEqual(versions["rust"], "1.90")
                self.assertEqual(versions["widget-extras-bin"], "1.2.3-1")
                self.assertIn("scottland-sunlight-0.4.16-1-x86_64.pkg.tar.zst",
                              companion["resolution_context"]["bundled_dependencies"])

    def test_release_body_failure_keeps_matching_signed_draft_private(self):
        self.write_report()
        self.body = "Run `scottland-check-fixture --removed-option`."
        with patch.object(publisher, "gh", side_effect=self.fake_github) as gh:
            with self.assertRaisesRegex(ValueError, r"release body:1:.*--removed-option"):
                publisher.publish("v0.4.16", self.root, self.report)
            self.assertFalse(any(call.args[:2] == ("release", "edit") for call in gh.mock_calls))


if __name__ == "__main__":
    unittest.main()
