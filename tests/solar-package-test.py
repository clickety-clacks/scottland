#!/usr/bin/env python3
"""Exercise the split PKGBUILD functions and verify file/optdepend ownership."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]

with tempfile.TemporaryDirectory(prefix="solar-package-") as temp:
    scratch = Path(temp)
    startdir = ROOT/"packaging/arch"
    fakebin = scratch/"bin"
    fakebin.mkdir()
    meson = fakebin/"meson"
    meson.write_text("#!/bin/sh\n# Meson install payload is unrelated to solar file ownership.\nexit 0\n")
    meson.chmod(0o755)
    pkgroot = scratch/"packages"
    srcdir = scratch/"src"
    (srcdir/"tools/bin").mkdir(parents=True)
    resolver = srcdir/"tools/lib/agent_window_resolver"
    vendor = ROOT/"core/tools/vendor/agent_window_resolver"
    shutil.copytree(vendor, resolver)
    for path in [resolver, *resolver.rglob("*")]:
        path.chmod(0o700 if path.is_dir() else 0o600)
    (srcdir/"cargo/release").mkdir(parents=True)
    for relative in ("tools/bin/scottland", "cargo/release/attentiond"):
        artifact = srcdir/relative
        artifact.write_text("#!/bin/sh\nexit 0\n")
        artifact.chmod(0o755)
    (srcdir/"base.bundle").write_text("package fixture\n")
    (srcdir/"base.commit").write_text("package fixture\n")

    command = r'''
set -e
shopt -s nullglob
umask 077
startdir="$STARTDIR"
source "$STARTDIR/PKGBUILD"
printf 'SOURCE_VERSION=%s-%s\n' "$pkgver" "$pkgrel"
srcdir="$SRCDIR"
pkgdir="$PKGROOT/core"
pkgname=scottland
package_scottland
printf 'CORE_OPTS=%s\n' "${optdepends[*]}"
pkgdir="$PKGROOT/sunlight"
pkgname=scottland-sunlight
package_scottland-sunlight
printf 'SUNLIGHT_DEPENDS=%s\n' "${depends[*]}"
printf 'SUNLIGHT_OPTS=%s\n' "${optdepends[*]}"
'''
    result = subprocess.run(["bash", "-c", command], env=dict(os.environ, PATH=str(fakebin)+":"+os.environ.get("PATH", ""),
                                                                     STARTDIR=str(startdir), SRCDIR=str(srcdir), PKGROOT=str(pkgroot)),
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout+result.stderr
    core = pkgroot/"core/usr/lib/scottland"
    installed_resolver = core/"tools/lib/agent_window_resolver"
    assert installed_resolver.stat().st_mode & 0o777 == 0o755
    expected = {p.relative_to(vendor) for p in vendor.rglob("*")}
    assert {p.relative_to(installed_resolver) for p in installed_resolver.rglob("*")} == expected
    for relative in expected:
        installed = installed_resolver/relative
        if (vendor/relative).is_dir():
            assert installed.is_dir()
            assert installed.stat().st_mode & 0o777 == 0o755, installed
        else:
            assert installed.stat().st_mode & 0o777 == 0o644, installed
            assert installed.read_bytes() == (vendor/relative).read_bytes(), installed
    sunlight = pkgroot/"sunlight/usr/lib/scottland"
    assert not (core/"autostart.d/07-solar-theme").exists()
    assert not (core/"libexec/scottland-solar-theme").exists()
    assert (sunlight/"autostart.d/07-solar-theme").is_file()
    assert (sunlight/"libexec/scottland-solar-theme").is_file()
    assert "geoclue" in next(line for line in result.stdout.splitlines() if line.startswith("CORE_OPTS="))
    assert "geoclue" in next(line for line in result.stdout.splitlines() if line.startswith("SUNLIGHT_OPTS="))
    version = next(line.split("=", 1)[1] for line in result.stdout.splitlines()
                   if line.startswith("SOURCE_VERSION="))
    assert f"scottland={version}" in next(line for line in result.stdout.splitlines()
                                            if line.startswith("SUNLIGHT_DEPENDS="))
    print("PASS core package excludes Sunlight hook/script and retains Weather Geoclue optdepend")
    print("PASS standalone scottland-sunlight owns the hook/script and Geoclue optdepend")
    print("PASS standalone package requires the matching core version")
