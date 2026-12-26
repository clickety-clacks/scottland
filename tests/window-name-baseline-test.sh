#!/bin/bash
# Supplemental comparison leg (not for merge): the same window-name journey as
# tests/window-name-test.sh, run against scottland-window-name built separately from the
# pre-change base commit in its own worktree and Cargo target directory.
set -euo pipefail
cd "$(dirname "$0")/.."
base=cf6b12d005963993f336b85c155aefafdd16fd2c
scratch=${SCOTTLAND_TEST_SCRATCH:?set SCOTTLAND_TEST_SCRATCH}
tree=$scratch/base-src
git worktree add --detach "$tree" "$base" >/dev/null
trap 'git worktree remove --force "$tree" >/dev/null 2>&1 || true' EXIT
printf 'base_commit=%s\nbase_tree=%s\n' "$(git -C "$tree" rev-parse HEAD)" "$(git -C "$tree" rev-parse 'HEAD^{tree}')"
cargo install --quiet --locked --path "$tree/core/tools/bin/scottland-window-name" \
  --root "$scratch/base-tools" --target-dir "$scratch/base-cargo" --force --no-track
base_bin=$scratch/base-tools/bin/scottland-window-name
head_bin=$(realpath build/hooks/libexec/scottland-window-name)
printf 'base_tool_sha256=%s\nhead_tool_sha256=%s\n' "$(sha256sum <"$base_bin" | cut -d' ' -f1)" \
  "$(sha256sum <"$head_bin" | cut -d' ' -f1)"
[[ $(sha256sum <"$base_bin") != $(sha256sum <"$head_bin") ]] || { echo 'base and head tools are identical' >&2; exit 1; }
SCOTTLAND_WINDOW_NAME_BIN=$base_bin bash tests/window-name-test.sh
