#!/bin/bash
# Install alongside Hyprland on the stock x86_64 Omarchy 4.5.0-3 package set.
set -euo pipefail

echo "Supported by this archive installer: stock Omarchy 4.5.0-3 on x86_64."
echo "Apple Silicon/aarch64 is not supported yet, including Omarchy 4.5 ARM and Omarchy Mac 4.0.x."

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
sudo pacman-key --add "$work/gooarchy.asc"
sudo pacman-key --lsign-key "$fingerprint"

arch_archive=https://archive.archlinux.org/repos/2026/11/05/extra/os/x86_64
scottland_archive=https://github.com/clickety-clacks/gooarchy/releases/download/gooarchy-repo-89a33bf2ce89-20261203T045515Z-eecda1ff6d47-Tj8174

files=()
while read -r source name version architecture; do
  if installed=$(pacman -Q "$name" 2>/dev/null); then
    if [[ $installed != "$name $version" ]]; then
      printf 'This archive set expects %s %s. You have %s. No package transaction was run.\n' \
        "$name" "$version" "$installed"
      exit 1
    fi
    continue
  fi
  case $source in
    arch) url=$arch_archive ;;
    scottland) url=$scottland_archive ;;
  esac
  file="$name-$version-$architecture.pkg.tar.zst"
  curl --fail --location --output "$work/$file" "$url/$file"
  curl --fail --location --output "$work/$file.sig" "$url/$file.sig"
  files+=("$work/$file")
done <<'PACKAGES'
arch wf-config 0.11.0-1 x86_64
arch libliftoff 0.5.0-1 x86_64
arch wlroots0.20 0.20.2-1 x86_64
arch wayfire 0.11.0-1 x86_64
arch swaybg 1.2.2-1 x86_64
arch webp-pixbuf-loader 0.2.7-2 x86_64
scottland xdg-desktop-portal-wlr-gooarchy 0.8.4.gooarchy.1-1 x86_64
scottland agentd 0.3.5-1 x86_64
scottland agentd-attention 0.3.5-1 x86_64
scottland scottland 0.4.16-1 x86_64
scottland scottland-omarchy 0.4.16-1 any
scottland gooarchy-flavorings 0.2.2-1 any
PACKAGES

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
  sudo pacman --config "$work/pacman.conf" -U "${files[@]}"
fi
pacman -Q scottland scottland-omarchy gooarchy-flavorings
scottland-omarchy-setup
printf '\nSave your work, then choose Scottland from Omarchy menu > System > Switch Desktop.\n'
