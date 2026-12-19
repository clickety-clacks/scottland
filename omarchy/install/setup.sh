#!/bin/bash
# Guided package setup, run as the normal user in a visible terminal.
set -euo pipefail

pause_on_exit() {
  local status=$?
  if [[ -n ${work:-} ]]; then rm -rf -- "$work"; fi
  if (( status != 0 )); then
    echo "Scottland setup stopped. Fix the error above, then enable Scottland Setup to retry."
  fi
  read -r -p "Press Enter to close this guide. " _ || true
}
trap pause_on_exit EXIT

# This is a one-shot launcher. Re-enable it to reopen the guide, including after cancellation.
# Disabling destroys this service, which can close its IPC reply after committing.
# Trust the stock list readback only when it explicitly reports this plugin disabled.
if ! disable_output=$(omarchy plugin disable scottland.install 2>&1); then
  if omarchy plugin list --json | jq -e '
    any(.[]; .id == "scottland.install" and .enabled == false)
  ' >/dev/null; then
    echo "Setup launcher is disabled; continuing with the setup guide."
  else
    printf '%s\n' "$disable_output" >&2
    echo "Could not confirm that the setup launcher is disabled. Re-enable Scottland Setup to retry." >&2
    exit 1
  fi
fi
compat=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)/compat.json
supported=$(jq -r '[.supported[].series] | join(" and ")' "$compat")
architecture=$(uname -m)
if [[ $architecture != x86_64 ]]; then
  echo "The public installer currently serves Omarchy $supported on x86_64."
  echo "The signed repository does not currently provide aarch64 Scottland packages."
  echo "Your architecture is $architecture; this guide will not run the x86_64 package transaction."
  echo "No signing key or package configuration has been changed."
  echo "See the canonical guide for architecture-specific installation availability:"
  echo "https://github.com/clickety-clacks/scottland#install-and-upgrade-on-omarchy"
  exit 0
fi

omarchy_package=$(pacman -Q omarchy 2>/dev/null || true)
omarchy_version=${omarchy_package#omarchy }
if [[ ! $omarchy_version =~ ^([0-9]+\.[0-9]+)\.[0-9]+-[0-9.]+$ ]] ||
   ! jq -e --arg series "${BASH_REMATCH[1]}" 'any(.supported[]; .series == $series)' "$compat" >/dev/null; then
  echo "Supported: Omarchy $supported on x86_64. Found: ${omarchy_version:-no Omarchy package}."
  echo "This installer stops here. No signing key or system packages have been changed."
  echo "https://github.com/clickety-clacks/scottland#install-and-upgrade-on-omarchy"
  exit 0
fi

# Use the already-tested archive set on its exact stock package baseline.
# Its script owns the dependency list, signature checks and package transaction.
if [[ $omarchy_version == 4.5.0-3 ]]; then
  cat <<'STOCK'
Scottland setup for stock Omarchy 4.5.0-3

This uses the tested compatible signed package archive set without a full system
update or adding a repository to pacman.conf. You will inspect the signing key,
confirm its fingerprint and trust, and review the sudo package transaction.
The existing adapter setup configures themes, shortcuts and screen sharing.
Nothing switches your desktop. Closing this terminal stops the guide.
The setup launcher is disabled; re-enable Scottland Setup to retry.
STOCK
  read -r -p "Begin signed package setup? [y/N] " answer
  [[ $answer == y || $answer == Y ]] || exit 0
  script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
  bash "$script_dir/stock-4.5.sh"
  exit 0
fi

cat <<INTRO
Scottland signed package setup
Public signed packages: Omarchy $supported on x86_64.

This installs the desktop, its Omarchy adapter and matching themes from Scottland's
signed package repository at gooarchy.com. Signed Scottland packages currently
support x86_64 only; ARM packages are not available from this repository.
You will inspect the signing-key fingerprint, enroll it with sudo, edit pacman.conf,
update Omarchy, review the package transaction, and run the adapter setup.
Adapter setup also builds and replaces the screen-sharing portal with Gooarchy's fork.
Nothing switches your desktop. Closing this terminal stops the guide.
The setup launcher has been disabled so it will not reopen on each login.
INTRO
read -r -p "Begin signed package setup? [y/N] " answer
[[ $answer == y || $answer == Y ]] || exit 0

work=$(mktemp -d)
curl --fail --location --output "$work/gooarchy.asc" \
  https://raw.githubusercontent.com/clickety-clacks/gooarchy/85d94e7d426fe96b169a217805511080f6ad7b4b/packaging/keys/gooarchy.asc
gpg --show-keys --with-fingerprint "$work/gooarchy.asc"
echo "Expected fingerprint: F56B 5368 815D 6C60 7C41 265A 69FC C98C 28CD 08EC"
read -r -p "Does the displayed fingerprint match exactly? Type yes to enroll and trust it: " answer
[[ $answer == yes ]] || { echo "Signing key was not enrolled."; exit 0; }
sudo pacman-key --add "$work/gooarchy.asc"
sudo pacman-key --lsign-key F56B5368815D6C607C41265A69FCC98C28CD08EC

cat <<'REPO'
In the editor, add this section to /etc/pacman.conf if it is not already present:

[gooarchy]
Server = https://gooarchy.com
SigLevel = PackageRequired DatabaseOptional

Keep package signature checking enabled. Save and close the editor to continue.
REPO
read -r -p "Open sudoedit /etc/pacman.conf? [y/N] " answer
[[ $answer == y || $answer == Y ]] || exit 0
sudoedit /etc/pacman.conf
read -r -p "Is the Gooarchy section configured as shown? [y/N] " answer
[[ $answer == y || $answer == Y ]] || exit 0

if ! omarchy update; then
  echo "Omarchy update failed. No Scottland packages were installed by this guide."
  echo "Resolve the updater error (including any titlebars dependency conflict), then retry."
  echo "A successful omarchy update is required; do not skip it."
  exit 1
fi
sudo pacman -S scottland scottland-omarchy gooarchy-flavorings
pacman -Q scottland scottland-omarchy gooarchy-flavorings
scottland-omarchy-setup
cat <<'DONE'
Setup finished. Read the adapter output above for screen-sharing portal results.
Save your work, then choose Scottland in Omarchy menu > System > Switch Desktop,
or run scottland-switch to open that dialog. Switching closes the current desktop
and all its windows. This guide does not switch for you.
To reopen setup later: omarchy plugin enable scottland.install
Removing the setup plugin does not uninstall the desktop packages.
DONE
