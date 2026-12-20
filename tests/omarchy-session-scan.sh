#!/bin/bash
# For each Omarchy release and release candidate newer than the newest one Scottland was tested with
# (omarchy/compat.json), list the migrations, login files and packages that could change how a
# session starts, and open one issue that also asks for the two VM tests.
# It prompts a review: nothing flagged does not mean nothing broke.
#
#   tests/omarchy-session-scan.sh                  open an issue for each new version (scheduled)
#   tests/omarchy-session-scan.sh v4.5.0 v4.6.0    print the report for one step
set -euo pipefail

out=build/omarchy-session-scan
upstream=$out/upstream.git
words='sddm|greetd|display-manager|uwsm|wayland-session|graphical-session|/etc/pam\.d|logind|autologin'
words+='|hyprland\.desktop|xdg-desktop-portal|compositor'
words+='|(pacman|pkg).*(hyprland|quickshell|aquamarine|wlroots)'
files='(install/login/|default/(sddm|greetd|splash|uwsm|wayland-sessions)/|etc/(pam\.d|greetd|sddm\.conf\.d)/'
files+='|etc/systemd/system/(greetd|sddm)|bin/omarchy-system-(login|logout))'
packages='^[+-](sddm|greetd|seatd|uwsm|hyprland|quickshell|aquamarine|wlroots|xdg-desktop-portal|polkit)'

git_up() { git --git-dir="$upstream" -c gc.auto=0 -c maintenance.auto=false "$@"; }

report() {
  local from=$1 to=$2 migration text found
  echo "Changes from Omarchy $from to $to: https://github.com/omacom/omarchy/compare/$from...$to"
  printf '\n**Migrations that mention login, session or compositor parts**\n\n'
  found=$(git_up diff --no-renames --diff-filter=AM --name-only "$from" "$to" -- migrations |
    while read -r migration; do
      text=$(git_up show "$to:$migration" | grep -vE '^[[:space:]]*#' || true)
      grep -qiE "$words" <<<"$text" || continue
      printf -- '- [%s](https://github.com/omacom/omarchy/blob/%s/%s): `%s`\n' \
        "${migration#migrations/}" "$to" "$migration" "$(sed -n '1{s/^echo //;s/[`"]//g;p}' <<<"$text")"
    done)
  echo "${found:-None.}"
  printf '\n**Login files changed**\n\n'
  found=$(git_up diff --no-renames --name-status "$from" "$to" | tr '\t' ' ' | grep -E "^[A-Z] $files" |
    sed -E 's/^(.) (.*)/- \1 `\2`/' || true)
  echo "${found:-None.}"
  printf '\n**Login and compositor packages added (+) or removed (-)**\n\n'
  found=$(git_up diff "$from" "$to" -- 'install/*.packages' | grep -E "$packages" | sort -u | sed 's/.*/- `&`/' || true)
  echo "${found:-None.}"
}

mkdir -p "$out"
rm -rf "$upstream"
git clone --quiet --bare --filter=blob:none https://github.com/omacom/omarchy.git "$upstream"
if (($# == 2)); then
  report "$1" "$2"
  exit
fi

repo=${GITHUB_REPOSITORY:?}
last=v$(jq -r '.supported | max_by(.series | split(".") | map(tonumber)) | .tested | sub("-.*"; "")' omarchy/compat.json)
# $last may have no tag upstream, so add it before sorting; the report then starts from the tag before it.
# "~" makes sort put a candidate before its release.
sorted=$({ git_up tag --list; echo "$last"; } | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+(-rc[0-9]+)?$' |
  sed 's/-rc/~rc/' | sort -Vu | sed 's/~rc/-rc/')
from=$last
[[ -n $(git_up tag --list "$last") ]] || from=$(grep -FxB1 "$last" <<<"$sorted" | head -1)
mapfile -t tags < <(sed "1,/^${last//./\\.}\$/d" <<<"$sorted")
((${#tags[@]})) || echo "No Omarchy release or candidate newer than $last"

for tag in "${tags[@]}"; do
  title="Test Scottland with Omarchy $tag"
  known=$(gh issue list --repo "$repo" --state all --limit 100 --search "$title in:title" --json title |
    jq --arg title "$title" 'any(.[]; .title == $title)')
  if [[ $known == true ]]; then
    echo "$tag: already has an issue"
    continue
  fi
  {
    report "$from" "$tag"
    cat <<BODY

**To do**

- [ ] Read the changes above.
- [ ] \`tests/omarchy-vm-version-test.py clean ${tag#v}\`
- [ ] \`tests/omarchy-vm-version-test.py upgrade ${tag#v}\`

Run both on an isolated test host. For a series that \`omarchy/compat.json\` does not list yet, pass
packages built with it listed (\`--packages\`). When both pass, record the version in
\`omarchy/compat.json\`; that also lets the update through. When one fails, say so here.
BODY
  } >"$out/$tag.md"
  gh issue create --repo "$repo" --title "$title" --body-file "$out/$tag.md"
done
