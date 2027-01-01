#!/usr/bin/env python3
"""Publish a staged Scottland release after checking the exact VM-tested package set."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from customer_boundary import inspect, write_receipt

REPO = "clickety-clacks/scottland"
PACKAGES = {"scottland", "scottland-omarchy", "scottland-sunlight"}
ROUTES = {"readme", "one_line_installer", "github_pacman_u", "add_plugin"}
TAG = r"v[0-9]+\.[0-9]+\.[0-9]+(?:-rc[0-9]+)?"
CORE_MODULE = "usr/lib/wayfire/libscottland.so"


def require_sha256(value: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("invalid SHA-256 in VM evidence")


def package_rows(rows: list[dict], *, signed: bool) -> dict[str, dict]:
    result = {}
    for row in rows:
        name = row["package"]
        if name not in PACKAGES or name in result:
            raise ValueError(f"unexpected or duplicate Scottland package: {name}")
        identity = {key: row[key] for key in ("package", "version", "architecture", "archive_sha256")}
        require_sha256(identity["archive_sha256"])
        if signed or "signature_sha256" in row:
            require_sha256(row["signature_sha256"])
            identity["signature_sha256"] = row["signature_sha256"]
        result[name] = identity
    return result


def module_digest(archive: Path) -> str:
    module = subprocess.run(
        ["tar", "-xOf", str(archive), CORE_MODULE], check=True, capture_output=True
    ).stdout
    if not module:
        raise ValueError("candidate Core archive has an empty native module")
    return hashlib.sha256(module).hexdigest()



def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, text=True, capture_output=True).stdout


def verified_candidate(bundle: Path, evidence_path: Path) -> tuple[dict[str, str], str, str]:
    manifest_path = bundle / "manifest.json"
    signatures_path = bundle / "SIGNATURES.json"
    manifest = json.loads(manifest_path.read_text())
    signatures = json.loads(signatures_path.read_text())
    evidence = json.loads(evidence_path.read_text())
    if evidence["schema"] != "scottland.omarchy-install.v1":
        raise ValueError("unsupported Omarchy install evidence schema")
    if evidence.get("status", "pass") != "pass" or evidence.get("publication_identity_bound", True) is not True:
        raise ValueError("VM evidence is incomplete or failed")
    candidate = evidence["candidate"]
    commit = candidate["scottland_commit"]
    tested_tag = candidate["scottland_tag"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(TAG, tested_tag) or not candidate["release_id"]:
        raise ValueError("invalid tested candidate source identity")
    vm = evidence["vm"]
    if vm["architecture"] != "x86_64" or vm["omarchy_version"] != "4.5.0-3" or not vm["wayfire_version"]:
        raise ValueError("VM evidence does not cover stock x86_64 Omarchy 4.5.0-3")
    require_sha256(vm["image_sha256"])
    require_sha256(evidence["run_evidence"]["sha256"])

    signed = evidence["payloads"]["gooarchy-signed-repo"]
    manifest_sha = digest(manifest_path)
    if signed["manifest_sha256"] != manifest_sha or signatures["manifest_sha256"] != manifest_sha:
        raise ValueError("VM evidence is for a different package manifest")
    if signed["signature_receipt_sha256"] != digest(signatures_path):
        raise ValueError("VM evidence is for a different signed transfer")

    packages = [p for p in manifest["packages"] if p["name"] in PACKAGES]
    if len(packages) != len(PACKAGES) or {p["name"] for p in packages} != PACKAGES:
        raise ValueError("the candidate must include one Core, Omarchy adapter and Sunlight archive")
    signature_rows = {row["filename"]: row for row in signatures["signatures"]}
    identities = {}
    assets = {}
    for package in packages:
        name, filename = package["name"], package["filename"]
        if not re.fullmatch(r"scottland[A-Za-z0-9.+_-]*\.pkg\.tar\.zst", filename) or filename in assets:
            raise ValueError(f"unexpected or duplicate package asset name: {filename}")
        archive = bundle / "payload" / filename
        sha = digest(archive)
        signature = signature_rows[filename]
        sig_sha = digest(bundle / "signatures" / (filename + ".sig"))
        if sha != package["sha256"] or sha != signature["payload_sha256"] or sig_sha != signature["signature_sha256"]:
            raise ValueError(f"candidate payload or signature differs from the transfer: {filename}")
        source = package["source_revision"]
        if f"tag:{tested_tag} (resolved {commit})" not in source and f"; commit:{commit};" not in source:
            raise ValueError(f"candidate package source does not match the VM evidence: {filename}")
        assets[filename] = sha
        identities[name] = dict(package=name, version=package["version"], architecture=package["architecture"],
                                archive_sha256=sha, signature_sha256=sig_sha)
        if name == "scottland":
            core_sha = module_digest(archive)
    if "scottland-github" not in evidence["payloads"]:
        raise ValueError("VM evidence does not bind the intended GitHub draft archives")

    github = {name: {k: v for k, v in row.items() if k != "signature_sha256"}
              for name, row in identities.items()}
    if package_rows(signed["archives"], signed=True) != identities or package_rows(
        evidence["payloads"]["scottland-github"], signed=False
    ) != github:
        raise ValueError("receipt archive identities differ from the candidate")

    routes = evidence["routes"]
    if set(routes) != ROUTES:
        raise ValueError("VM evidence must cover all four public install routes")
    for route, result in routes.items():
        if result["result"] != "pass" or result.get("fresh_overlay", True) is not True:
            raise ValueError(f"Scottland did not start in the VM for {route}")
        require_sha256(result["install_evidence"]["sha256"])
        require_sha256(result["desktop_evidence"]["sha256"])
        installed = package_rows(result["installed_packages"], signed=False)
        if not {"scottland", "scottland-omarchy"} <= installed.keys() or any(
            row != (identities[name] if "signature_sha256" in row else github[name])
            for name, row in installed.items()
        ):
            raise ValueError(f"installed archives differ from the candidate for {route}")
        if result["loaded_core_sha256"] != core_sha or result["adapter_version"] != github["scottland-omarchy"]["version"]:
            raise ValueError(f"running Core or adapter version differs from the candidate for {route}")
    return assets, tested_tag, commit


def verified_companions(bundle: Path, filenames: set[str]) -> dict[str, str]:
    """Bind attached companion packages to the same signed transfer as Core."""
    if not filenames:
        return {}
    manifest = json.loads((bundle / "manifest.json").read_text())
    signatures = json.loads((bundle / "SIGNATURES.json").read_text())
    assets = {}
    for filename in sorted(filenames):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]*\.pkg\.tar\.zst", filename):
            raise ValueError(f"unexpected companion package asset name: {filename}")
        packages = [row for row in manifest["packages"] if row["filename"] == filename]
        receipts = [row for row in signatures["signatures"] if row["filename"] == filename]
        if len(packages) != 1 or len(receipts) != 1 or packages[0]["name"] in PACKAGES:
            raise ValueError(f"draft companion package is not uniquely bound to the signed transfer: {filename}")
        sha = digest(bundle / "payload" / filename)
        sig_sha = digest(bundle / "signatures" / (filename + ".sig"))
        if (sha != packages[0]["sha256"] or sha != receipts[0]["payload_sha256"]
                or sig_sha != receipts[0]["signature_sha256"]):
            raise ValueError(f"candidate payload or signature differs from the transfer: {filename}")
        assets[filename] = sha
    return assets


def publish(tag: str, bundle: Path, evidence: Path) -> None:
    if not re.fullmatch(TAG, tag):
        raise ValueError("expected a Scottland version tag such as v0.4.16 or v0.4.16-rc1")
    assets, tested_tag, commit = verified_candidate(bundle, evidence)
    tested = json.loads(gh("api", f"repos/{REPO}/commits/{tested_tag}"))
    if tested["sha"] != commit:
        raise ValueError("tested tag no longer resolves to the tested commit")
    final = json.loads(gh("api", f"repos/{REPO}/commits/{tag}"))
    if final["commit"]["tree"]["sha"] != tested["commit"]["tree"]["sha"]:
        raise ValueError("release tag source tree differs from the tested Scottland source")

    release = json.loads(
        gh("release", "view", tag, "--repo", REPO, "--json", "isDraft,isPrerelease,assets,body")
    )
    if release["isDraft"] is not True or release["isPrerelease"] != ("-rc" in tag):
        raise ValueError("stage the release as a draft with the correct prerelease status first")
    package_assets = {asset["name"] for asset in release["assets"] if ".pkg.tar." in asset["name"] and not asset["name"].endswith(".sig")}
    if not set(assets) <= package_assets:
        raise ValueError("the draft package assets differ from the tested manifest")
    assets.update(verified_companions(bundle, package_assets - assets.keys()))
    with TemporaryDirectory(prefix="scottland-release-check-") as directory:
        gh("release", "download", tag, "--repo", REPO, "--dir", directory,
           "--pattern", "*.pkg.tar.zst", "--pattern", "SHA256SUMS")
        for name, sha256 in assets.items():
            if digest(Path(directory) / name) != sha256:
                raise ValueError(f"draft asset differs from the VM-tested package: {name}")
        sums = {tuple(line.split()) for line in (Path(directory) / "SHA256SUMS").read_text().splitlines()}
        if sums != {(sha256, name) for name, sha256 in assets.items()}:
            raise ValueError("draft SHA256SUMS does not match the VM-tested packages")

        # These private copies have the hashes already established against
        # the staged signed bundle. Scan the copies before editing the draft.
        body = release["body"]
        report = inspect(
            [Path(directory) / name for name in assets], body, tag=tag, source_commit=final["sha"],
            assets={item["name"]: assets.get(item["name"]) for item in release["assets"]},
        )
        receipt = bundle / "CHECK-A.json"
        write_receipt(receipt, report)
        if report["status"] != "pass":
            sections = {row["filename"]: row for row in report["archives"].values()}
            sections["release"] = report["release_body"]
            findings = [
                f"{name}: {row['file']}:{row['line']}: {row['reference']} ({row['reason']})"
                for name, section in sections.items() for row in section["findings"]
            ]
            raise ValueError("Check A failed (see CHECK-A.json)\n" + "\n".join(findings))
        notes = Path(directory) / "verified-release-notes.md"
        notes.write_text(body, encoding="utf-8")
        latest = "--latest=false" if release["isPrerelease"] else "--latest"
        print(gh("release", "edit", tag, "--repo", REPO, "--draft=false", latest,
                 "--notes-file", str(notes)).strip())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="pushed tag with a staged GitHub draft")
    parser.add_argument("--signed-bundle", required=True, type=Path, help="signed Gooarchy transfer directory")
    parser.add_argument("--omarchy-install-evidence", required=True, type=Path, help="clean-VM test report")
    args = parser.parse_args()
    try:
        publish(args.tag, args.signed_bundle, args.omarchy_install_evidence)
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"Scottland release: {error.stderr.strip()}\n")
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"Scottland release: {error}\n")


if __name__ == "__main__":
    main()
