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

REPO = "clickety-clacks/scottland"
PACKAGES = {"scottland", "scottland-omarchy", "scottland-sunlight"}
ROUTES = {"readme", "one-line", "github-pacman-u", "add-plugin"}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, text=True, capture_output=True).stdout


def verified_candidate(bundle: Path, evidence_path: Path) -> tuple[dict[str, str], str]:
    manifest_path = bundle / "manifest.json"
    signatures_path = bundle / "SIGNATURES.json"
    manifest = json.loads(manifest_path.read_text())
    evidence = json.loads(evidence_path.read_text())
    if evidence["manifest_sha256"] != digest(manifest_path):
        raise ValueError("VM evidence is for a different package manifest")
    if evidence["signature_receipt_sha256"] != digest(signatures_path):
        raise ValueError("VM evidence is for a different signed transfer")
    if evidence["architecture"] != "x86_64" or evidence["omarchy_package"] != "4.5.0-3":
        raise ValueError("VM evidence does not cover stock x86_64 Omarchy 4.5.0-3")

    routes = evidence["routes"]
    if set(routes) != ROUTES:
        raise ValueError("VM evidence must cover all four public install routes")
    for route, result in routes.items():
        if result["status"] != "passed" or result["session_started"] is not True:
            raise ValueError(f"Scottland did not start in the VM for {route}")

    packages = {p["name"]: p for p in manifest["packages"] if p["name"] in PACKAGES}
    if set(packages) != PACKAGES:
        raise ValueError("the candidate must include Scottland core, Omarchy adapter and Sunlight")
    assets = {}
    source_trees = set()
    source_commits = set()
    for package in packages.values():
        filename = package["filename"]
        if not re.fullmatch(r"scottland[A-Za-z0-9.+_-]*\.pkg\.tar\.zst", filename):
            raise ValueError(f"unexpected package asset name: {filename}")
        if digest(bundle / "payload" / filename) != package["sha256"]:
            raise ValueError(f"candidate payload does not match the tested manifest: {filename}")
        source = re.search(r"; commit:([0-9a-f]{40}); tree:([0-9a-f]{40});", package["source_revision"])
        if not source:
            raise ValueError(f"missing source identity for candidate package: {filename}")
        source_commits.add(source[1])
        source_trees.add(source[2])
        assets[filename] = package["sha256"]
    if source_commits != {evidence["scottland_source_commit"]} or len(source_trees) != 1:
        raise ValueError("candidate package source does not match the VM evidence")
    return assets, source_trees.pop()


def publish(tag: str, bundle: Path, evidence: Path) -> None:
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-rc[0-9]+)?", tag):
        raise ValueError("expected a Scottland version tag such as v0.4.16 or v0.4.16-rc1")
    assets, source_tree = verified_candidate(bundle, evidence)
    tree = gh("api", f"repos/{REPO}/commits/{tag}", "--jq", ".commit.tree.sha").strip()
    if tree != source_tree:
        raise ValueError("release tag source tree differs from the tested Scottland source")

    release = json.loads(
        gh("release", "view", tag, "--repo", REPO, "--json", "isDraft,isPrerelease,assets")
    )
    if release["isDraft"] is not True or release["isPrerelease"] != ("-rc" in tag):
        raise ValueError("stage the release as a draft with the correct prerelease status first")
    package_assets = {asset["name"] for asset in release["assets"] if ".pkg.tar." in asset["name"]}
    if package_assets != set(assets):
        raise ValueError("the draft package assets differ from the tested manifest")
    with TemporaryDirectory(prefix="scottland-release-check-") as directory:
        gh("release", "download", tag, "--repo", REPO, "--dir", directory,
           "--pattern", "*.pkg.tar.zst", "--pattern", "SHA256SUMS")
        for name, sha256 in assets.items():
            if digest(Path(directory) / name) != sha256:
                raise ValueError(f"draft asset differs from the VM-tested package: {name}")
        sums = {tuple(line.split()) for line in (Path(directory) / "SHA256SUMS").read_text().splitlines()}
        if sums != {(sha256, name) for name, sha256 in assets.items()}:
            raise ValueError("draft SHA256SUMS does not match the VM-tested packages")

    latest = "--latest=false" if release["isPrerelease"] else "--latest"
    print(gh("release", "edit", tag, "--repo", REPO, "--draft=false", latest).strip())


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
