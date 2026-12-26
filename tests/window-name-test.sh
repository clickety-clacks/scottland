#!/bin/bash
# Window naming (docs/window-names.md WN-1..WN-14) through scottland-window-name against real
# windows in the caller's isolated headless session; never a physical display.
# SCOTTLAND_WINDOW_NAME_BIN selects another build of the tool (default: this checkout's build).
set -euo pipefail
cd "$(dirname "$0")/.."
: "${SCOTTLAND_HEADLESS_DIR:?set an isolated headless test directory}"
[[ ! -f $SCOTTLAND_HEADLESS_DIR/pid ]] || { echo 'headless directory occupied' >&2; exit 1; }
artifacts=${1:-$SCOTTLAND_HEADLESS_DIR.window-name-artifacts}
mkdir -p "$artifacts"
artifacts=$(realpath -- "$artifacts")
tool=$(realpath -m -- "${SCOTTLAND_WINDOW_NAME_BIN:-$PWD/build/hooks/libexec/scottland-window-name}")
[[ -x $tool ]] || { echo "scottland-window-name is not built: $tool (make test-hooks)" >&2; exit 2; }
# The Window-mode caption consumer finds the tool on the compositor's PATH.
mkdir -p "$artifacts/bin"
ln -sfn "$tool" "$artifacts/bin/scottland-window-name"
export SCOTTLAND_TEST_PATH=$artifacts/bin${SCOTTLAND_TEST_PATH:+:$SCOTTLAND_TEST_PATH}
tests/headless.sh start
cleanup() {
  cp "$SCOTTLAND_HEADLESS_DIR/wayfire.log" "$artifacts/wayfire.log" 2>/dev/null || true
  tests/headless.sh stop >/dev/null 2>&1
}
trap cleanup EXIT
python3 tests/window-name-test.py "$artifacts" "$tool"
