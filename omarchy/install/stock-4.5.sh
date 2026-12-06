#!/bin/bash
# Install alongside Hyprland on the stock x86_64 Omarchy 4.5.0-3 package set.
set -euo pipefail

echo "Supported by this archive installer: stock Omarchy 4.5.0-3 on x86_64."
echo "The public archive installer currently serves x86_64 only."

if [[ $(uname -m) != x86_64 || $(pacman -Q omarchy 2>/dev/null) != 'omarchy 4.5.0-3' ]]; then
  echo "The current Scottland release does not support Omarchy 4.6 yet. Support is coming."
  echo "This installer stops here. No signing key or system packages have been changed."
  echo "See https://github.com/clickety-clacks/scottland#install-and-upgrade-on-omarchy"
  exit 1
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

fingerprint=F56B5368815D6C607C41265A69FCC98C28CD08EC
curl -fsSL -o "$work/gooarchy.asc" \
  https://raw.githubusercontent.com/clickety-clacks/gooarchy/85d94e7d426fe96b169a217805511080f6ad7b4b/packaging/keys/gooarchy.asc
gpg --show-keys --with-fingerprint "$work/gooarchy.asc"
actual=$(gpg --batch --show-keys --with-colons "$work/gooarchy.asc" |
  awk -F: '$1 == "fpr" && !seen++ {print $10}')
[[ $actual == "$fingerprint" ]] || { echo "The signing key fingerprint does not match."; exit 1; }
printf 'Expected fingerprint: %s\n' "$fingerprint"
read -r -p "Type yes to trust this key and review the signed package install: " answer
[[ $answer == yes ]] || exit 0

arch_archive=https://archive.archlinux.org/repos/2026/11/05/extra/os/x86_64
scottland_archive=https://gooarchy.com
repo_packages=(
  xdg-desktop-portal-wlr-gooarchy agentd agentd-attention
  scottland scottland-omarchy gooarchy-flavorings
)

# Read a signed repository snapshot in scratch space and leave the system databases alone.
curl --fail --location --output "$work/gooarchy.db" "$scottland_archive/gooarchy.db"
curl --fail --location --output "$work/gooarchy.db.sig" "$scottland_archive/gooarchy.db.sig"
gpg --batch --dearmor --output "$work/gooarchy.gpg" "$work/gooarchy.asc"
gpgv --status-fd 1 --keyring "$work/gooarchy.gpg" "$work/gooarchy.db.sig" "$work/gooarchy.db" |
  awk -v fingerprint="$fingerprint" '$2 == "VALIDSIG" && $NF == fingerprint { verified = 1 }
    END { exit !verified }'

cat > "$work/archives" <<'PACKAGES'
arch wf-config 0.11.0-1
arch libliftoff 0.5.0-1
arch wlroots0.20 0.20.2-1
arch wayfire 0.11.0-1
arch swaybg 1.2.2-1
arch webp-pixbuf-loader 0.2.7-2
PACKAGES
python3 - "$work/gooarchy.db" "${repo_packages[@]}" >> "$work/archives" <<'PYTHON'
import sys
import tarfile
from pathlib import PurePosixPath

archive_path, *targets = sys.argv[1:]
packages = {}
with tarfile.open(archive_path) as archive:
    for entry in archive:
        if not entry.isfile() or PurePosixPath(entry.name).name != "desc":
            continue
        fields = dict(
            field.split("\n", 1)
            for field in archive.extractfile(entry).read().decode().strip().split("\n\n")
        )
        name = fields["%NAME%"]
        if name in targets:
            filename = fields["%FILENAME%"]
            if not filename.endswith(".pkg.tar.zst") or PurePosixPath(filename).name != filename:
                sys.exit(f"Unexpected package filename in the signed repository: {filename}")
            packages[name] = (fields["%VERSION%"], filename, fields["%SHA256SUM%"])

for name in targets:
    if name not in packages:
        sys.exit(f"The signed repository does not contain {name}.")
    print("scottland", name, *packages[name])
PYTHON

files=()
while read -r source name version file expected_hash; do
  if installed=$(pacman -Q "$name" 2>/dev/null); then
    if [[ $installed != "$name $version" ]]; then
      printf 'This archive set expects %s %s. You have %s. No package transaction was run.\n' \
        "$name" "$version" "$installed"
      exit 1
    fi
    continue
  fi
  case $source in
    arch)
      url=$arch_archive
      file="$name-$version-x86_64.pkg.tar.zst"
      ;;
    scottland) url=$scottland_archive ;;
  esac
  curl --fail --location --output "$work/$file" "$url/$file"
  curl --fail --location --output "$work/$file.sig" "$url/$file.sig"
  if [[ -n $expected_hash ]]; then
    if ! printf '%s  %s\n' "$expected_hash" "$work/$file" | sha256sum --check --status; then
      printf 'Downloaded %s does not match the signed repository. No packages were installed.\n' "$file" >&2
      exit 1
    fi
  fi
  files+=("$work/$file")
done < "$work/archives"

# Require detached signatures and resolve only against installed packages and these archives.
awk '
  /^[[:blank:]]*\[/ {
    if ($0 !~ /^[[:blank:]]*\[options\]/) exit
    in_options = 1
    print
    print "LocalFileSigLevel = Required TrustedOnly"
    next
  }
  in_options && $0 !~ /^[[:blank:]]*LocalFileSigLevel[[:blank:]]*=/ { print }
' /etc/pacman.conf > "$work/pacman.conf"
if (("${#files[@]}")); then
  sudo pacman-key --add "$work/gooarchy.asc"
  sudo pacman-key --lsign-key "$fingerprint"
  sudo pacman --config "$work/pacman.conf" -U "${files[@]}"
fi
pacman -Q scottland scottland-omarchy gooarchy-flavorings
scottland-omarchy-setup
printf '\nSave your work, then choose Scottland from Omarchy menu > System > Switch Desktop.\n'
