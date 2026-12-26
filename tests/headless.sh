#!/bin/bash
# A Scottland session with no screen, for testing without touching anyone's display: the real
# config (shipped base + generated fragments, e.g. imported shortcuts) and the repo's plugin
# build, driven with Wayfire's stipc virtual input. It runs only hooks that stay inside the test
# session: never 05-import-environment (would repoint the user's systemd services) or
# 20-omarchy-shell; 06-watch-config is opt in with --config-watcher so it rebuilds only this
# session's private config.
#
#   tests/headless.sh start [--omarchy] [--widgets]   start; --omarchy adds the Hyprland shim and
#                                         Lua host (--hyprland-start also runs the config's
#                                         startup handlers: fixture HOMEs only); --widgets adds the widget service, on a private
#                                         D-Bus session bus (all headless sessions have a private bus)
#                                         (SCOTTLAND_WIDGET_PATH and SCOTTLAND_WIDGET_SCOPE pass through)
#                                         --gdb runs Wayfire under gdb; SIGINT to that gdb prints
#                                         all thread stacks into wayfire.log, then resumes
#                                         --stock omits Scottland for a protocol control
#                                         SCOTTLAND_TEST_PRELOAD=LIB preloads LIB into Wayfire only
#                                         --config-watcher starts the existing isolated config watcher
#                                         SCOTTLAND_TEST_WRAP=EXE wraps only the Omarchy monitor
#                                         fixture's run-owned --omarchy Wayfire launch
#   tests/headless.sh run CMD [ARGS...]   run CMD inside it (scottland-exec: its own environment)
#   tests/headless.sh ipc METHOD [JSON]   call its Wayfire IPC (e.g. stipc/feed_key)
#   tests/headless.sh stop [--preserve-scratch]
#
# Requires bubblewrap to put a run-owned runtime view at XDG_RUNTIME_DIR without changing its
# value. All runtime files and TMPDIR then live under the validated checkout build scratch.
# Put SCOTTLAND_HEADLESS_DIR under the checkout's build/ directory.
# Helpers come from this checkout (make test-hooks) if built, else the dev install. Set
# SCOTTLAND_HEADLESS_DIR to run test sessions of several checkouts at once.
# SCOTTLAND_HEADLESS_ISOLATION=1 is the runner path: it requires a fresh owned scratch root,
# keeps session metadata there, preserves XDG_RUNTIME_DIR, and refuses unsafe cleanup.
#
# Example: tests/headless.sh start --omarchy && tests/headless.sh run foot &
#          tests/headless.sh ipc stipc/feed_key '{"key":"KEY_LEFTMETA","state":true}'
set -euo pipefail
repo=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
runtime=$(realpath -e -- "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}")
uid=$(id -u)
build=$(realpath -m -- "$repo/build")
# SCOTTLAND_HEADLESS_DIR: where this test session keeps its state, so test sessions of several
# checkouts (e.g. agents on branches sharing a test machine) can run at once.
dir=$(realpath -m -- "${SCOTTLAND_HEADLESS_DIR:-$build/headless}")
runtime_scratch=$dir/runtime
tmp_scratch=$dir/tmp
owner=$dir/.scottland-headless-owner
session_mode_record=$dir/.scottland-headless-mode
start_failure_file=$dir/.headless-start-failure.txt
start_stderr_copy=$dir/.headless-start-stderr.log
start_diagnostics_dir=
start_stage_file=
start_stderr_file=
inside=0
if [[ ${1:-} == __scottland_headless_private_runtime ]]; then
  inside=1
  shift
fi
private_wrap_present=0
private_wrap_path=
private_wrap_identity=
if ((inside)) && [[ ${1:-} == __scottland_headless_test_wrap ]]; then
  shift
  [[ $# -ge 2 ]] || { echo 'private compositor wrapper record is incomplete' >&2; exit 2; }
  private_wrap_path=$1
  private_wrap_identity=$2
  shift 2
  private_wrap_present=1
fi
isolation=${SCOTTLAND_HEADLESS_ISOLATION:-0}
# Capture before the clean-environment purge, then remove it. It is never exported, added to PATH,
# or accepted from the private-runtime environment; the outer process transports only a validated
# path and identity as private argv.
test_wrap=${SCOTTLAND_TEST_WRAP:-}
unset SCOTTLAND_TEST_WRAP
compositor_command=(wayfire)
private_runtime_args=(__scottland_headless_private_runtime)
wrapper_received_path=
wrapper_received_identity=

wrapper_start_requested() {
  [[ ${1:-} == start ]] || return 1
  shift
  for option in "$@"; do
    [[ $option == --omarchy ]] && return 0
  done
  return 1
}

safe_owned_directory() {
  local path=$1 mode canonical
  [[ -d $path && ! -L $path ]] || return 1
  canonical=$(realpath -e -- "$path") || return 1
  [[ $canonical == "$path" && $(stat -c %u -- "$path") == "$uid" ]] || return 1
  mode=$(stat -c %a -- "$path") || return 1
  (( (8#$mode & 0022) == 0 && (8#$mode & 07000) == 0 ))
}

safe_build_subtree() {
  local root=$1 relative current component
  [[ $root == "$build_root"/* && $root != "$build_root" ]] || return 1
  relative=${root#"$build_root"/}
  current=$build_root
  local -a components=()
  IFS=/ read -r -a components <<<"$relative"
  for component in "${components[@]}"; do
    [[ -n $component ]] || return 1
    current="$current/$component"
    safe_owned_directory "$current" || return 1
  done
}

wrapper_identity() {
  local path=$1 stat_record digest
  stat_record=$(stat -c '%d:%i:%h:%u:%a:%s:%y:%z' -- "$path") || return 1
  digest=$(sha256sum -- "$path") || return 1
  printf '%s:%s\n' "$stat_record" "${digest%% *}"
}

validate_test_wrapper() {
  local path=$1 expected_identity=${2:-} build_root fixture_root scratch_root canonical mode current_identity
  [[ $path == /* ]] || { echo 'SCOTTLAND_TEST_WRAP must be absolute' >&2; return 1; }
  build_root=$(realpath -e -- "$repo/build") || {
    echo 'SCOTTLAND_TEST_WRAP requires an existing checkout build/ directory' >&2; return 1;
  }
  [[ $build_root == "$repo/build" ]] && safe_owned_directory "$repo" && \
    safe_owned_directory "$build_root" || {
    echo 'SCOTTLAND_TEST_WRAP requires canonical, run-owned, safe checkout/build parents' >&2
    return 1
  }

  fixture_root="$build_root/omarchy-monitors-fixture"
  scratch_root=${SCOTTLAND_TEST_SCRATCH:-}
  if [[ $path == "$fixture_root/wrap-compositor" ]]; then
    safe_owned_directory "$fixture_root" || {
      echo 'SCOTTLAND_TEST_WRAP fixture parent must be a canonical, run-owned safe directory' >&2
      return 1
    }
  elif [[ -n $scratch_root && $path == "$scratch_root/wrap-compositor" ]]; then
    [[ $scratch_root == /* ]] || {
      echo 'SCOTTLAND_TEST_SCRATCH must be absolute for a compositor wrapper' >&2; return 1;
    }
    canonical=$(realpath -e -- "$scratch_root") || {
      echo 'SCOTTLAND_TEST_SCRATCH does not exist' >&2; return 1;
    }
    [[ $canonical == "$scratch_root" && $canonical == "$build_root"/* && $canonical != "$build_root" ]] && \
      safe_build_subtree "$canonical" || {
      echo 'SCOTTLAND_TEST_SCRATCH must be a canonical, run-owned safe child of build/' >&2
      return 1
    }
    mode=$(stat -c %a -- "$canonical") || return 1
    (( 8#$mode == 0700 )) || {
      echo 'SCOTTLAND_TEST_SCRATCH must be mode 700 for a compositor wrapper' >&2; return 1;
    }
  else
    echo 'SCOTTLAND_TEST_WRAP is allowed only as wrap-compositor in the run-owned build fixture or scratch' >&2
    return 1
  fi

  canonical=$(realpath -e -- "$path") || {
    echo 'SCOTTLAND_TEST_WRAP target does not exist' >&2; return 1;
  }
  [[ $canonical == "$path" && ! -L $path && -f $path && -x $path && \
     $(stat -c %h -- "$path") == 1 && \
     $(stat -c %u -- "$path") == "$uid" ]] || {
    echo 'SCOTTLAND_TEST_WRAP must be a canonical, run-owned regular executable, not a symlink' >&2
    return 1
  }
  mode=$(stat -c %a -- "$path") || return 1
  (( (8#$mode & 0022) == 0 && (8#$mode & 07000) == 0 && (8#$mode & 0111) != 0 )) || {
    echo 'SCOTTLAND_TEST_WRAP has unsafe permissions' >&2; return 1;
  }
  current_identity=$(wrapper_identity "$path") || return 1
  if [[ -n $expected_identity && $current_identity != "$expected_identity" ]]; then
    echo 'SCOTTLAND_TEST_WRAP changed after outer validation' >&2
    return 1
  fi
  wrapper_received_path=$canonical
  wrapper_received_identity=$current_identity
}

if ((inside)) && [[ -n $test_wrap ]]; then
  echo 'SCOTTLAND_TEST_WRAP is accepted only at the outer headless entry' >&2
  exit 2
fi
if [[ -n $test_wrap || $private_wrap_present == 1 ]]; then
  [[ $isolation != 1 ]] || {
    echo 'SCOTTLAND_TEST_WRAP is allowed only for normal start --omarchy' >&2
    exit 2
  }
  wrapper_start_requested "$@" || {
    echo 'SCOTTLAND_TEST_WRAP is allowed only for normal start --omarchy' >&2
    exit 2
  }
  [[ -z ${SCOTTLAND_TEST_PRELOAD:-} ]] || {
    echo 'SCOTTLAND_TEST_WRAP cannot be combined with SCOTTLAND_TEST_PRELOAD' >&2
    exit 2
  }
  if ((inside)); then
    [[ $private_wrap_present == 1 ]] || { echo 'private compositor wrapper record is missing' >&2; exit 2; }
    validate_test_wrapper "$private_wrap_path" "$private_wrap_identity" || exit 2
  else
    validate_test_wrapper "$test_wrap" || exit 2
    private_runtime_args+=(__scottland_headless_test_wrap "$wrapper_received_path" "$wrapper_received_identity")
  fi
  compositor_command=("$wrapper_received_path" wayfire)
fi
private_runtime_args+=("$@")
case "$dir/" in
  "$build"/*) ;;
  *) echo 'SCOTTLAND_HEADLESS_DIR must be a child of this checkout build/' >&2; exit 2 ;;
esac
[[ $dir != "$build" ]] || { echo 'SCOTTLAND_HEADLESS_DIR cannot be the build directory itself' >&2; exit 2; }
[[ -d $runtime && $(stat -c %u -- "$runtime") == "$uid" ]] || {
  echo "XDG_RUNTIME_DIR must be an existing directory owned by uid $uid" >&2
  exit 2
}
verify_owner() {
  [[ -d $dir && ! -L $dir && -f $owner && ! -L $owner ]] || {
    echo 'headless scratch has no regular owner record; refusing to use or remove it' >&2
    return 1
  }
  [[ $(sed -n '1p' "$owner") == "$uid" && $(sed -n '2p' "$owner") == "$runtime" && \
     $(sed -n '3p' "$owner") == "${SCOTTLAND_HEADLESS_OWNER:-}" ]] || {
    echo 'headless scratch belongs to another uid or runtime; refusing to use or remove it' >&2
    return 1
  }
  [[ -d $runtime_scratch && ! -L $runtime_scratch && -d $tmp_scratch && ! -L $tmp_scratch ]] || {
    echo 'headless runtime/TMPDIR scratch is missing or redirected; refusing to continue' >&2
    return 1
  }
  [[ $(stat -c %u -- "$dir") == "$uid" && $(stat -c %u -- "$runtime_scratch") == "$uid" && \
     $(stat -c %u -- "$tmp_scratch") == "$uid" ]] || {
    echo 'headless scratch is not owned by this uid; refusing to use or remove it' >&2
    return 1
  }
  [[ $(stat -c %a -- "$dir") == 700 && $(stat -c %a -- "$runtime_scratch") == 700 && \
     $(stat -c %a -- "$tmp_scratch") == 700 ]] || {
    echo 'headless scratch permissions must remain private (0700)' >&2
    return 1
  }
}
wayfire_process_is_ours() {
  python3 - "$1" "$dir/wayfire.ini" <<'PY'
import pathlib, sys
try:
    args = pathlib.Path('/proc/' + sys.argv[1] + '/cmdline').read_bytes().split(b'\0')
    sys.exit(not (sys.argv[2].encode() in args and any(a.endswith(b'wayfire') for a in args)))
except OSError:
    sys.exit(1)
PY
}
scratch_mounts_clear() {
  python3 - "$dir" "$runtime_scratch" "$tmp_scratch" <<'PY'
import os, re, sys

roots = tuple(os.path.normpath(path) for path in sys.argv[1:])
def unescape_mount_path(path):
    return re.sub(r'\\([0-7]{3})', lambda match: chr(int(match.group(1), 8)), path)

try:
    with open('/proc/self/mountinfo', encoding='utf-8') as mountinfo:
        for line in mountinfo:
            fields = line.split()
            if len(fields) < 5:
                continue
            mounted = unescape_mount_path(fields[4])
            if any(mounted == root or mounted.startswith(root + os.sep) for root in roots):
                print(f'refusing to remove headless scratch while a mount remains at {mounted}',
                      file=sys.stderr)
                sys.exit(1)
except OSError as error:
    print(f'cannot verify headless scratch mounts; preserving scratch: {error}', file=sys.stderr)
    sys.exit(1)
PY
}
remove_owned_scratch() {
  verify_owner || return 1
  scratch_mounts_clear || return 1
  rm -rf -- "$dir"
}
created_scratch=0
cleanup_created_scratch() {
  status=$?
  trap - EXIT
  if ((status != 0 && created_scratch)) && [[ -d $dir && ! -L $dir ]]; then
    rm -rf -- "$dir"
  fi
  exit "$status"
}
if ((inside == 0)); then
  action=${1:-}
  preserve_scratch=0
  case ${1:-} in
    start)
      command -v bwrap >/dev/null || { echo 'headless tests need bubblewrap for runtime isolation' >&2; exit 2; }
      if [[ -e $dir || -L $dir ]]; then
        verify_owner || exit 2
      else
        mkdir -m 700 -- "$dir"
        created_scratch=1
        trap cleanup_created_scratch EXIT
        mkdir -m 700 -- "$runtime_scratch" "$tmp_scratch"
        printf '%s\n%s\n%s\n' "$uid" "$runtime" "${SCOTTLAND_HEADLESS_OWNER:-}" >"$owner"
        chmod 600 -- "$owner"
        trap - EXIT
        created_scratch=0
      fi
      ;;
    stop)
      if [[ $# -gt 2 || ( -n ${2:-} && ${2:-} != --preserve-scratch ) ]]; then
        echo 'stop accepts only the optional --preserve-scratch flag' >&2
        exit 2
      fi
      [[ ${2:-} != --preserve-scratch ]] || preserve_scratch=1
      [[ -e $dir || -L $dir ]] || exit 0
      command -v bwrap >/dev/null || { echo 'headless cleanup needs bubblewrap for runtime isolation' >&2; exit 2; }
      verify_owner || exit 2
      ;;
    run|ipc)
      command -v bwrap >/dev/null || { echo 'headless commands need bubblewrap for runtime isolation' >&2; exit 2; }
      verify_owner || exit 2
      ;;
  *)
      sed -n '8,20p' "$0" >&2
      exit 1
      ;;
  esac
  session_userns_args=()
  if [[ -f $dir/display ]]; then
    compositor=$(cat "$dir/compositor.pid" 2>/dev/null || true)
    if [[ $compositor =~ ^[0-9]+$ ]] && kill -0 "$compositor" 2>/dev/null; then
      wayfire_process_is_ours "$compositor" || {
        echo 'headless compositor PID is not this run; refusing to join its namespace' >&2
        exit 2
      }
      if ! exec {session_userns_fd}<"/proc/$compositor/ns/user"; then
        echo 'cannot open this headless session user namespace; refusing an isolated run' >&2
        exit 2
      fi
      session_userns_args=(--userns "$session_userns_fd")
    elif [[ ${1:-} == run || ${1:-} == ipc ]]; then
      echo 'headless compositor is not live; refusing to run outside its session namespace' >&2
      exit 2
    fi
  elif [[ $action == stop ]]; then
    # A startup can fail after Wayfire starts but before the display/environment markers are
    # published. Join only when the partial-start PID still proves it is this run's Wayfire.
    for pid_file in "$dir/compositor.pid" "$dir/pid"; do
      cleanup_pid=$(cat "$pid_file" 2>/dev/null || true)
      if [[ $cleanup_pid =~ ^[0-9]+$ ]] && kill -0 "$cleanup_pid" 2>/dev/null; then
        wayfire_process_is_ours "$cleanup_pid" || {
          echo 'partial headless PID is not this run; refusing to join its namespace' >&2
          exit 2
        }
        if ! exec {session_userns_fd}<"/proc/$cleanup_pid/ns/user"; then
          echo 'cannot open this partial headless session user namespace; preserving scratch' >&2
          exit 2
        fi
        session_userns_args=(--userns "$session_userns_fd")
        break
      fi
    done
  fi
  bwrap_args=(--bind / / --dev-bind /dev /dev)
  if ((${#session_userns_args[@]})); then
    bwrap_args+=("${session_userns_args[@]}")
  fi
  bwrap_args+=(--bind "$runtime_scratch" "$runtime" --bind "$tmp_scratch" /tmp
    --setenv XDG_RUNTIME_DIR "$runtime" --setenv TMPDIR "$tmp_scratch")
  start_stderr_forwarded=0
  start_diagnostics_ready=0
  start_stderr_fd=
  record_start_failure() {
    local status=$1 stage=private-runtime candidate stderr_state=unavailable wayfire_state=absent
    if [[ -n $start_stage_file && -f $start_stage_file && ! -L $start_stage_file ]]; then
      candidate=$(sed -n '1p' "$start_stage_file" 2>/dev/null || true)
      case $candidate in
        validate-isolation|prepare-session|prepare-config|generate-config|launch-wayfire|wait-for-socket|validate-session|record-compositor|ready)
          stage=$candidate
          ;;
      esac
    fi
    if [[ -n $start_stderr_file && -f $start_stderr_file && ! -L $start_stderr_file ]]; then
      stderr_state=empty
      [[ ! -s $start_stderr_file ]] || stderr_state=present
    fi
    if [[ -s $dir/wayfire.log && -f $dir/wayfire.log && ! -L $dir/wayfire.log ]]; then
      wayfire_state=present
    fi
    [[ ! -e $start_failure_file && ! -L $start_failure_file && \
       ! -e $start_stderr_copy && ! -L $start_stderr_copy ]] || return 1
    printf 'stage=%s\nstatus=%s\nstderr=%s\nwayfire_log=%s\n' \
      "$stage" "$status" "$stderr_state" "$wayfire_state" >"$start_failure_file" || return 1
    chmod 600 -- "$start_failure_file" || return 1
    if [[ -n $start_stderr_file ]]; then
      cp -- "$start_stderr_file" "$start_stderr_copy" || return 1
      chmod 600 -- "$start_stderr_copy" || return 1
    fi
    printf 'headless start failed at stage=%s (status=%s); owned diagnostics are retained with scratch\n' \
      "$stage" "$status" >&2 || true
    return 0
  }
  forward_start_stderr() {
    ((start_stderr_forwarded == 0)) || return 0
    if [[ -f $start_stderr_file && ! -L $start_stderr_file ]]; then
      cat -- "$start_stderr_file" >&2 || true
    fi
    start_stderr_forwarded=1
  }
  cleanup_start_diagnostics() {
    [[ -n $start_diagnostics_dir ]] || return 0
    [[ -d $start_diagnostics_dir && ! -L $start_diagnostics_dir && \
       $(stat -c '%u:%a' -- "$start_diagnostics_dir" 2>/dev/null || true) == "$uid:700" ]] || {
      echo 'temporary startup diagnostics changed; preserving them' >&2 || true
      return 1
    }
    rm -rf -- "$start_diagnostics_dir"
  }
  # Widget scopes belong to the login's user manager. Keep the rest of the runtime private,
  # but make its manager socket reachable from this test's runtime view.
  if [[ -S $runtime/systemd/private ]]; then
    bwrap_args+=(--dir "$runtime/systemd" --bind "$runtime/systemd/private" "$runtime/systemd/private")
  fi
  finish_start() {
    status=$?
    trap - EXIT INT TERM HUP
    if ((status != 0)); then
      forward_start_stderr
      if [[ -d $dir && ! -L $dir ]] && verify_owner; then
        if record_start_failure "$status"; then
          cleanup_start_diagnostics || true
        else
          echo "startup diagnostics preserved at $start_diagnostics_dir" >&2 || true
        fi
        if ! "$repo/tests/headless.sh" stop --preserve-scratch; then
          echo 'failed to stop partial headless session; preserving owned scratch for inspection' >&2 || true
        fi
      else
        echo "startup diagnostics preserved at $start_diagnostics_dir" >&2 || true
      fi
    else
      cleanup_start_diagnostics || true
    fi
    exit "$status"
  }
  if [[ $action == start ]]; then
    # Keep captures outside session scratch until its freshness checks pass. On failure,
    # copy them into owned scratch before the existing preserve-scratch cleanup.
    start_diagnostics_dir=$(mktemp -d -m 700 -- "$build/.headless-start.XXXXXX" 2>/dev/null) || {
      start_diagnostics_dir=
      echo 'private headless startup diagnostics unavailable; continuing without capture' >&2 || true
    }
    if [[ -n $start_diagnostics_dir ]]; then
      start_stage_file=$start_diagnostics_dir/stage
      start_stderr_file=$start_diagnostics_dir/stderr.log
    fi
    trap finish_start EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    trap 'exit 129' HUP
    if [[ -n $start_diagnostics_dir ]] && \
       (umask 077; set -o noclobber; : >"$start_stage_file" && : >"$start_stderr_file") && \
       chmod 600 -- "$start_stage_file" "$start_stderr_file" && \
       printf 'private-runtime\n' >"$start_stage_file"; then
      start_diagnostics_ready=1
    else
      start_stage_file=
      start_stderr_file=
      echo 'private headless startup diagnostics unavailable; continuing without capture' >&2 || true
    fi
  fi
  # Explicitly bind /dev in the root-bind namespace so Bash can open /dev/null and the
  # compositor can see its render node. Reuse a live session's user namespace for later
  # invocations so run processes retain access to that session's /proc entries; runtime and
  # TMPDIR are still privately bound to this run's owned scratch.
  if [[ $action == start && $start_diagnostics_ready == 1 ]] && \
     { exec {start_stderr_fd}>>"$start_stderr_file"; } 2>/dev/null; then
    if SCOTTLAND_HEADLESS_DIAGNOSTICS_DIR="$start_diagnostics_dir" bwrap "${bwrap_args[@]}" -- \
      "$repo/tests/headless.sh" "${private_runtime_args[@]}" \
      2>&"$start_stderr_fd" {start_stderr_fd}>&-; then
      status=0
    else
      status=$?
    fi
    exec {start_stderr_fd}>&- 2>/dev/null || true
    forward_start_stderr
  else
    if [[ $action == start && $start_diagnostics_ready == 1 ]]; then
      start_stderr_file=
      echo 'private headless startup stderr capture unavailable; continuing without capture' >&2 || true
    fi
    if bwrap "${bwrap_args[@]}" -- \
      "$repo/tests/headless.sh" "${private_runtime_args[@]}"; then
      status=0
    else
      status=$?
    fi
  fi
  if [[ $action == stop && $status -eq 0 && $preserve_scratch -eq 0 ]]; then
    remove_owned_scratch || exit 2
    echo 'removed run-owned headless scratch after its private namespace exited'
  fi
  exit "$status"
fi
verify_owner || exit 2
export XDG_RUNTIME_DIR=$runtime TMPDIR=$tmp_scratch SCOTTLAND_HEADLESS_DIR=$dir
startup_diagnostics=0
start_diagnostics_dir=${SCOTTLAND_HEADLESS_DIAGNOSTICS_DIR:-}
if [[ -n $start_diagnostics_dir ]]; then
  start_stage_file=$start_diagnostics_dir/stage
  start_stderr_file=$start_diagnostics_dir/stderr.log
  case $start_diagnostics_dir in
    "$build"/*)
      if [[ -d $start_diagnostics_dir && ! -L $start_diagnostics_dir && \
            $(stat -c '%u:%a' -- "$start_diagnostics_dir" 2>/dev/null) == "$uid:700" && \
            -f $start_stage_file && ! -L $start_stage_file && \
            -f $start_stderr_file && ! -L $start_stderr_file && \
            $(stat -c '%u:%a' -- "$start_stage_file" 2>/dev/null) == "$uid:600" && \
            $(stat -c '%u:%a' -- "$start_stderr_file" 2>/dev/null) == "$uid:600" ]]; then
        startup_diagnostics=1
      else
        echo 'headless startup diagnostics unavailable; continuing without capture' >&2 || true
        start_diagnostics_dir=
        start_stage_file=
        start_stderr_file=
      fi
      ;;
    *)
      echo 'headless startup diagnostics unavailable; continuing without capture' >&2 || true
      start_diagnostics_dir=
      start_stage_file=
      start_stderr_file=
      ;;
  esac
fi
isolation=${SCOTTLAND_HEADLESS_ISOLATION:-0}
if [[ $isolation == 1 ]]; then
  scratch=${SCOTTLAND_TEST_SCRATCH:?isolated headless mode requires a private scratch directory}
  scratch=$(realpath -m -- "$scratch")
  build_root=$(realpath -m -- "$repo/build")
  case $scratch in
    "$build_root"/*) ;;
    *) echo 'isolated headless scratch must be below this checkout build/' >&2; exit 2 ;;
  esac
  [[ -d $scratch && ! -L $scratch && $(stat -c '%u:%a' -- "$scratch") == "$(id -u):700" ]] || {
    echo 'isolated headless scratch must be an owned mode-700 directory' >&2; exit 2;
  }
  dir=$(realpath -m -- "$dir")
  case $dir in
    "$scratch"/*) ;;
    *) echo 'isolated headless state must be below its private scratch directory' >&2; exit 2 ;;
  esac
  session_dir="$dir/session"
  if [[ -n ${SCOTTLAND_SESSION_DIR:-} && $(realpath -m -- "$SCOTTLAND_SESSION_DIR") != "$session_dir" ]]; then
    echo 'isolated session metadata must stay in the headless run directory' >&2; exit 2
  fi
else
  session_dir=${SCOTTLAND_SESSION_DIR:-$runtime/scottland}
fi
export SCOTTLAND_SESSION_DIR=$session_dir
# The checkout's own helpers (make test-hooks) when it has them, else the dev install, else the
# package's. SCOTTLAND_TEST_HOOKS: a test's own helper directory instead, e.g. a distro's test
# adding its config.d generators to this checkout's helpers.
hooks=${SCOTTLAND_TEST_HOOKS:-$repo/build/hooks}
[[ -d $hooks/libexec ]] || hooks=${XDG_DATA_HOME:-$HOME/.local/share}/scottland/dev
[[ -d $hooks/libexec ]] || hooks=/usr/lib/scottland
exec_tool=$hooks/libexec/scottland-exec

display() { cat "$dir/display"; }
session_process_is_ours() {
  python3 - "$1" "$dir" "$runtime" "$tmp_scratch" "$2" <<'PY'
import pathlib, sys
pid, scratch, runtime, tmpdir, display = sys.argv[1:]
try:
    entries = pathlib.Path('/proc/' + pid + '/environ').read_bytes().split(b'\0')
    env = dict(entry.split(b'=', 1) for entry in entries if b'=' in entry)
except OSError:
    sys.exit(1)
expected = {
    b'SCOTTLAND_HEADLESS_DIR': scratch.encode(),
    b'TMPDIR': tmpdir.encode(),
    b'XDG_RUNTIME_DIR': runtime.encode(),
    b'XDG_STATE_HOME': (scratch + '/state').encode(),
    b'WAYLAND_DISPLAY': display.encode(),
}
sys.exit(not all(env.get(key) == value for key, value in expected.items()))
PY
}
session_process_group_state() {
  python3 - "$1" "$dir" "$runtime" "$tmp_scratch" "$2" <<'PY'
import pathlib, sys
group, scratch, runtime, tmpdir, display = sys.argv[1:]
expected = {
    b'SCOTTLAND_HEADLESS_DIR': scratch.encode(),
    b'TMPDIR': tmpdir.encode(),
    b'XDG_RUNTIME_DIR': runtime.encode(),
    b'XDG_STATE_HOME': (scratch + '/state').encode(),
    b'WAYLAND_DISPLAY': display.encode(),
}
found = False
for entry in pathlib.Path('/proc').iterdir():
    if not entry.name.isdigit():
        continue
    try:
        stat = (entry / 'stat').read_text()
        fields = stat[stat.rfind(')') + 2:].split()
        if int(fields[2]) != int(group) or fields[0] in ('Z', 'X'):
            continue
        found = True
        values = dict(item.split(b'=', 1) for item in
                      (entry / 'environ').read_bytes().split(b'\0') if b'=' in item)
        if any(values.get(key) != value for key, value in expected.items()):
            sys.exit(2)
    except (OSError, ValueError, IndexError, PermissionError):
        # A process disappearing during the snapshot is harmless; a surviving process
        # with unreadable identity is not safe to signal or forget.
        if entry.exists():
            sys.exit(2)
sys.exit(0 if found else 1)
PY
}
record_start_stage() {
  ((startup_diagnostics)) || return 0
  printf '%s\n' "$1" 2>/dev/null >"$start_stage_file" || true
}
stop_color_scheme_watcher() {
  local pid_file helper group result group_alive
  pid_file="$session_dir/$name.color-scheme.pid"
  [[ ! -e $pid_file && ! -L $pid_file ]] && return 0
  [[ -f $pid_file && ! -L $pid_file ]] || {
    echo 'color-scheme watcher record is not a regular file; preserving scratch' >&2
    return 2
  }
  helper=$(sed -n 1p "$pid_file" 2>/dev/null || true)
  [[ $helper =~ ^[0-9]+$ ]] || {
    echo 'color-scheme watcher record has an invalid PID; preserving scratch' >&2
    return 2
  }
  if kill -0 "$helper" 2>/dev/null; then
    if ! session_process_is_ours "$helper" "$name" || \
       ! grep -qa -e scottland-display -e scottland-color-scheme "/proc/$helper/cmdline" 2>/dev/null; then
      echo 'color-scheme watcher identity changed; preserving its pid record and scratch' >&2
      return 2
    fi
    group=$(ps -o pgid= -p "$helper" | tr -d ' ')
    if [[ $group == "$helper" ]]; then
      if session_process_group_state "$helper" "$name"; then :
      else
        result=$?
        [[ $result == 1 ]] || {
          echo 'color-scheme watcher group identity is ambiguous; preserving scratch' >&2
          return 2
        }
      fi
      kill -- "-$helper" 2>/dev/null || true
      group_alive=1
      for _ in $(seq 30); do
        if session_process_group_state "$helper" "$name"; then
          group_alive=1
          sleep 0.1
        else
          result=$?
          if [[ $result == 1 ]]; then group_alive=0; break; fi
          echo 'color-scheme watcher group identity changed; preserving scratch' >&2
          return 2
        fi
      done
      if ((group_alive)); then
        if session_process_group_state "$helper" "$name"; then :
        else
          result=$?
          [[ $result == 1 ]] || {
            echo 'color-scheme watcher group identity is ambiguous; preserving scratch' >&2
            return 2
          }
        fi
        kill -9 -- "-$helper" 2>/dev/null || true
        for _ in $(seq 30); do
          if session_process_group_state "$helper" "$name"; then
            sleep 0.1
          else
            result=$?
            if [[ $result == 1 ]]; then group_alive=0; break; fi
            echo 'color-scheme watcher group identity changed after SIGKILL; preserving scratch' >&2
            return 2
          fi
        done
      fi
      ((group_alive == 0)) || {
        echo 'color-scheme watcher process group did not exit; preserving scratch' >&2
        return 2
      }
    else
      kill "$helper" 2>/dev/null || true
      for _ in $(seq 30); do
        session_process_is_ours "$helper" "$name" || break
        sleep 0.1
      done
      if session_process_is_ours "$helper" "$name"; then kill -9 "$helper" 2>/dev/null || true; fi
      session_process_is_ours "$helper" "$name" && {
        echo 'color-scheme watcher did not exit; preserving scratch' >&2
        return 2
      }
    fi
  fi
  rm -f -- "$pid_file"
}
read_session_signature() {
  python3 - "$1" <<'PY'
import pathlib, re, sys

path = pathlib.Path(sys.argv[1])
try:
    if path.is_symlink() or not path.is_file():
        sys.exit(2)
    entries = path.read_bytes().split(b'\0')
except OSError:
    sys.exit(2)
signatures = [entry.split(b'=', 1)[1] for entry in entries
              if entry.startswith(b'HYPRLAND_INSTANCE_SIGNATURE=')]
if not signatures:
    print('')
    sys.exit(0)
if len(signatures) != 1 or not re.fullmatch(rb'scottland_[A-Za-z0-9_-]+', signatures[0]):
    sys.exit(2)
try:
    print(signatures[0].decode('ascii'))
except UnicodeDecodeError:
    sys.exit(2)
PY
}
validate_session_environment() {
  local session_display=$1 expected_signature=$2 env_file actual_signature
  env_file="$session_dir/$session_display.env"
  [[ -d $session_dir && ! -L $session_dir && -f $env_file && \
     ! -L $env_file && -s $env_file ]] || {
    echo 'headless session environment record is missing or redirected; preserving runtime and scratch' >&2
    return 1
  }
  if ! actual_signature=$(read_session_signature "$env_file"); then
    echo 'headless session signature is invalid; preserving runtime and scratch' >&2
    return 1
  fi
  [[ $actual_signature == "$expected_signature" ]] || {
    echo 'headless session signature does not match its owned mode record; preserving runtime and scratch' >&2
    return 1
  }
}
session_shim_process_state() {
  # Return 0 for this run's live shim, 1 when the PID has exited, and 2 when
  # identity cannot be proved. The lock lives in this run's private runtime,
  # but its PID may still be stale or reused.
  python3 - "$1" "$dir" "$runtime" "$tmp_scratch" "$2" "$3" \
    "${SCOTTLAND_HEADLESS_OWNER:-}" "$4" <<'PY'
import pathlib, sys

pid, scratch, runtime, tmpdir, display, signature, owner, shim = sys.argv[1:]
proc = pathlib.Path('/proc') / pid
try:
    stat = (proc / 'stat').read_bytes()
except FileNotFoundError:
    sys.exit(1)
except OSError:
    sys.exit(2)
try:
    state = stat[stat.rfind(b')') + 2:].split()[0]
except (IndexError, ValueError):
    sys.exit(2)
if state in (b'Z', b'X'):
    sys.exit(1)
try:
    entries = (proc / 'environ').read_bytes().split(b'\0')
    env = dict(entry.split(b'=', 1) for entry in entries if b'=' in entry)
    command = (proc / 'cmdline').read_bytes().split(b'\0')
except FileNotFoundError:
    sys.exit(1)
except OSError:
    sys.exit(2)
expected = {
    b'SCOTTLAND_HEADLESS_DIR': scratch.encode(),
    b'TMPDIR': tmpdir.encode(),
    b'XDG_RUNTIME_DIR': runtime.encode(),
    b'XDG_STATE_HOME': (scratch + '/state').encode(),
    b'WAYLAND_DISPLAY': display.encode(),
    b'HYPRLAND_INSTANCE_SIGNATURE': signature.encode(),
}
if owner:
    expected[b'SCOTTLAND_HEADLESS_OWNER'] = owner.encode()
if not all(env.get(key) == value for key, value in expected.items()) or \
   shim.encode() not in command:
    sys.exit(2)
sys.exit(0)
PY
}
stop_session_shim() {
  local pid=$1 display=$2 signature=$3 shim=$4 process_state signal
  if session_shim_process_state "$pid" "$display" "$signature" "$shim"; then
    :
  else
    process_state=$?
    if ((process_state == 1)); then return 0; fi
    echo "headless shim PID $pid is not this run's shim; preserving runtime and scratch" >&2
    return 1
  fi
  for signal in TERM KILL; do
    if [[ $signal == TERM ]]; then
      kill -TERM "$pid" 2>/dev/null || true
    else
      # Revalidate the exact run-owned process immediately before escalation.
      if session_shim_process_state "$pid" "$display" "$signature" "$shim"; then
        kill -KILL "$pid" 2>/dev/null || true
      else
        process_state=$?
        if ((process_state == 1)); then return 0; fi
        echo "headless shim PID $pid changed identity before forced stop; preserving runtime and scratch" >&2
        return 1
      fi
    fi
    for _ in $(seq 30); do
      if session_shim_process_state "$pid" "$display" "$signature" "$shim"; then
        sleep 0.1
      else
        process_state=$?
        if ((process_state == 1)); then return 0; fi
        echo "headless shim PID $pid no longer proves this run; preserving runtime and scratch" >&2
        return 1
      fi
    done
  done
  echo "headless shim PID $pid did not exit; preserving runtime and scratch" >&2
  return 1
}
stop_recorded_shim() {
  local session_display=$1 signature=$2 lock_dir lock hypr_pid shim
  [[ $signature =~ ^scottland_[A-Za-z0-9_-]+$ ]] || {
    echo 'headless shim session signature is missing or invalid; preserving runtime and scratch' >&2
    return 1
  }
  validate_session_environment "$session_display" "$signature" || return 1
  lock_dir="$runtime/hypr/$signature"
  lock="$lock_dir/hyprland.lock"
  [[ -d $runtime/hypr && ! -L $runtime/hypr && -d $lock_dir && \
     ! -L $lock_dir && -f $lock && ! -L $lock ]] || {
    echo 'headless shim lock path is missing, redirected, or not a regular file; preserving runtime and scratch' >&2
    return 1
  }
  [[ $(sed -n 2p "$lock") == "$session_display" ]] || {
    echo 'headless shim lock belongs to a different display; preserving runtime and scratch' >&2
    return 1
  }
  hypr_pid=$(sed -n 1p "$lock")
  [[ $hypr_pid =~ ^[0-9]+$ ]] || {
    echo 'headless shim lock has an invalid PID; preserving runtime and scratch' >&2
    return 1
  }
  shim="$hooks/libexec/scottland-hyprshim"
  stop_session_shim "$hypr_pid" "$session_display" "$signature" "$shim" || return 1
  # Remove the lock only after its process is gone or its exact run identity was
  # proved and the shim exited. All ambiguous lock cases preserve scratch.
  rm -rf -- "$lock_dir"
}

process_uses_config() {
  python3 - "$1" "$2" "${3:-}" <<'PY'
import pathlib, sys
pid, config, required = sys.argv[1:]
try:
    args = pathlib.Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    if config.encode() not in args:
        sys.exit(1)
    if required and not any(arg.rsplit(b"/", 1)[-1] == required.encode() for arg in args):
        sys.exit(1)
except OSError:
    sys.exit(1)
PY
}

process_group_uses_config() {
  python3 - "$1" "$2" <<'PY'
import os, pathlib, sys
group, config = int(sys.argv[1]), os.fsencode(sys.argv[2])
for entry in pathlib.Path("/proc").iterdir():
    if not entry.name.isdigit():
        continue
    try:
        pid = int(entry.name)
        if os.getpgid(pid) != group:
            continue
        args = (entry / "cmdline").read_bytes().split(b"\0")
        if config in args and any(arg.rsplit(b"/", 1)[-1] == b"wayfire" for arg in args):
            sys.exit(0)
    except (OSError, ProcessLookupError, PermissionError):
        pass
sys.exit(1)
PY
}

process_owns_session() {
  python3 - "$1" "$2" "$3" "$4" <<'PY'
import pathlib, sys
pid, display, session, executable = sys.argv[1:]
try:
    raw = pathlib.Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    env = dict(entry.split(b"=", 1) for entry in raw if b"=" in entry)
    argv = pathlib.Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    owned = (env.get(b"WAYLAND_DISPLAY") == display.encode() and
             env.get(b"SCOTTLAND_SESSION_DIR") == session.encode() and
             any(executable.encode() in arg for arg in argv))
    sys.exit(0 if owned else 1)
except OSError:
    sys.exit(1)
PY
}

case ${1:-} in
  start)
    record_start_stage validate-isolation
    if [[ $isolation == 1 ]]; then
      # --omarchy still runs inside this run's private runtime and bus; shim teardown below
      # requires the recorded environment, signature, lock and process identity.
      [[ ! -e $dir/pid && ! -L $dir/pid && ! -e $dir/display && ! -L $dir/display && \
         ! -e $session_dir && ! -L $session_dir ]] || {
        echo 'isolated headless directory is not fresh; refusing to reuse or remove it' >&2; exit 2;
      }
      if [[ -n $(find "$dir" -mindepth 1 -maxdepth 1 ! -name .scottland-headless-owner ! -name runtime ! -name tmp -print -quit) || \
            -n $(find "$runtime_scratch" -mindepth 1 ! -path "$runtime_scratch/systemd" \
                    ! -path "$runtime_scratch/systemd/private" -print -quit) || \
            -n $(find "$tmp_scratch" -mindepth 1 -print -quit) ]]; then
        echo 'isolated headless scratch is not fresh; preserving it for inspection' >&2
        exit 2
      fi
      mkdir -m 700 -- "$session_dir"
      [[ ! -e $session_mode_record && ! -L $session_mode_record ]] || {
        echo 'headless session mode marker already exists; refusing to start in reused scratch' >&2; exit 2
      }
      printf 'plain-pending\n' >"$session_mode_record"
      chmod 600 -- "$session_mode_record"
    else
      if [[ -f $dir/display && -f $dir/compositor.pid ]]; then
        compositor=$(cat "$dir/compositor.pid" 2>/dev/null || true)
        if [[ $compositor =~ ^[0-9]+$ ]] && wayfire_process_is_ours "$compositor"; then
          echo "already running on $(display)"
          exit 0
        fi
        echo 'headless scratch has stale session state; stop it or choose a fresh directory' >&2
        exit 1
      fi
      if [[ -e $dir/pid || -e $dir/display ]]; then
        echo 'headless scratch has partial session state; stop it or choose a fresh directory' >&2
        exit 1
      fi
      if [[ -n $(find "$dir" -mindepth 1 -maxdepth 1 ! -name .scottland-headless-owner ! -name runtime ! -name tmp -print -quit) || \
            -n $(find "$runtime_scratch" -mindepth 1 ! -path "$runtime_scratch/systemd" \
                    ! -path "$runtime_scratch/systemd/private" -print -quit) || \
            -n $(find "$tmp_scratch" -mindepth 1 -print -quit) ]]; then
        echo 'headless scratch is not fresh; stop it or choose a fresh directory' >&2
        exit 1
      fi
      [[ ! -e $session_mode_record && ! -L $session_mode_record ]] || {
        echo 'headless session mode marker already exists; refusing to start in reused scratch' >&2
        exit 2
      }
      printf 'plain-pending\n' >"$session_mode_record"
      chmod 600 -- "$session_mode_record"
    fi
    record_start_stage prepare-session
    started=(01-record-environment)
    shim_expected=0
    test_goo=${SCOTTLAND_TEST_GOO:-}
    test_gles=${SCOTTLAND_TEST_GOO_GLES:-}
    test_outputs=${SCOTTLAND_TEST_OUTPUTS:-${SCOTTLAND_HEADLESS_OUTPUTS:-1}}
    stock=0
    private_bus=1
    debugger=()
    for option in "${@:2}"; do
      case $option in
        --stock) stock=1 ;;
        --omarchy)
          printf 'shim-pending\n' >"$session_mode_record"
          shim_expected=1
          started+=(10-hyprshim 25-omarchy-override-report 30-lua-host)
          ;;
        # Runs the Hyprland config's startup handlers: only for a fixture HOME (the machine's
        # own config would start its real autostart apps inside the test session).
        --hyprland-start) started+=(45-hyprland-start) ;;
        --widgets) started+=(08-widget-bus); private_bus=1 ;;
        --config-watcher) started+=(06-watch-config) ;;
        --gdb)
          [[ $(realpath -m "$dir") == "$repo"/build/* ]] || {
            echo '--gdb requires SCOTTLAND_HEADLESS_DIR under this checkout build/ (stack logs can be large)' >&2
            exit 1
          }
          cat >"$dir/gdb.commands" <<'GDB'
set pagination off
set confirm off
run
while $_isvoid($_exitcode) && $_isvoid($_exitsignal)
thread apply all bt full
continue
end
GDB
          debugger=(gdb -q -batch -x "$dir/gdb.commands" --args) ;;
      esac
    done
    # SCOTTLAND_TEST_PRELOAD: a library preloaded into this Wayfire only (e.g. tests/transform-census.c).
    preload=()
    [[ -n ${SCOTTLAND_TEST_PRELOAD:-} ]] && preload=(env "LD_PRELOAD=$SCOTTLAND_TEST_PRELOAD")
    record_start_stage prepare-config
    (
      # A clean environment, as a display manager gives a login (not this shell's: an agent's or a
      # terminal's environment carries another desktop's variables and hides session gaps), plus
      # the session's own variables.
      for name in $(env | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p'); do
        case $name in
          HOME|USER|LOGNAME|SHELL|LANG|LC_*|TERM|TMPDIR|SCOTTLAND_TEST_PATH|SCOTTLAND_TEST_OUTPUT_NAMES|stock|test_goo|test_gles|test_outputs|debugger|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS|SCOTTLAND_WIDGET_PATH|SCOTTLAND_WIDGET_SCOPE|SCOTTLAND_HEADLESS_OUTPUTS|SCOTTLAND_HEADLESS_ISOLATION|SCOTTLAND_TEST_SCRATCH|SCOTTLAND_TEST_DISABLE_PRIMARY_SELECTION|SCOTTLAND_SESSION_DIR|SCOTTLAND_HEADLESS_DIR|SCOTTLAND_HEADLESS_OWNER|SCOTTLAND_HEADLESS_OWNER_DIR|SCOTTLAND_HEADLESS_DIAGNOSTICS_DIR|SCOTTLAND_SETTINGS_FALLBACKS_ONLY|SCOTTLAND_DBUS_LEGACY|repo|dir|hooks|runtime|exec_tool|started) ;;
          *) unset "$name" 2>/dev/null || true ;;
        esac
      done
      # SCOTTLAND_TEST_PATH: a test's stand-in commands, found before the system's.
      export PATH=${SCOTTLAND_TEST_PATH:+$SCOTTLAND_TEST_PATH:}/usr/local/bin:/usr/bin:/bin
      export SCOTTLAND_TEST_MODEL=1
      # Isolate every child's settings and logs, not just config generation. Keep the real
      # runtime so Wayland display names (and systemd widget scopes) remain unique.
      export XDG_CONFIG_HOME=$dir/config XDG_STATE_HOME=$dir/state XDG_CACHE_HOME=$dir/cache
      export SCOTTLAND_TEST_STATE=$dir/state
      # Quickshell hardcodes logs under $XDG_RUNTIME_DIR/quickshell. Bind only that
      # subtree for test clients, leaving Wayland/systemd sockets and display names alone.
      mkdir -p "$dir/bin" "$dir/quickshell" "$dir/state" "$dir/cache"
      command -v bwrap >/dev/null || { echo 'headless tests need bubblewrap for Quickshell logs' >&2; exit 1; }
      cat >"$dir/bin/quickshell" <<'WRAPPER'
#!/bin/sh
exec bwrap --bind / / --dev-bind /dev /dev --bind "$XDG_STATE_HOME/../quickshell" "$XDG_RUNTIME_DIR/quickshell" -- /usr/bin/quickshell "$@"
WRAPPER
      chmod +x "$dir/bin/quickshell"
      ln -s quickshell "$dir/bin/qs"
      export PATH=$dir/bin:$PATH
      export SCOTTLAND_HOOKS=$hooks XDG_CURRENT_DESKTOP=Scottland:Wayfire:wlroots XDG_SESSION_TYPE=wayland
      # Focus-mode hooks (full screen) touch the desktop (e.g. its notifications): a test session
      # runs only its own, from its folder.
      mkdir -p "$dir/focus.d"; export SCOTTLAND_FOCUS_HOOKS=$dir/focus.d
      for env_hook in "$hooks"/session-env.d/*.sh; do [[ -r $env_hook ]] && . "$env_hook"; done
      # Test this checkout's shipped defaults, not the installed package's possibly older base
      # config or the machine's personal settings (layout.ini, overrides.ini).
      mkdir -p "$dir/config/scottland"
      cp "$repo/core/config/scottland.ini" "$dir/config/scottland/scottland.ini"
      # The test's own edits to the built config, as a sed script that every rebuild inside this
      # session applies too (a shim `hyprctl reload`), so a rebuild never writes the machine's
      # live config and never drops the test plugin or hook list.
      # Record this compositor's environment before starting other autostart hooks. Widget
      # services and clients use the record to address this exact session.
      headless_autostart=$dir/headless-autostart
      {
        printf '%s\n' '#!/bin/sh' 'set -eu' 'hooks=${SCOTTLAND_HOOKS:?}'
        printf '%s\n' '"$hooks/autostart.d/01-record-environment"'
        for hook in "${started[@]:1}"; do
          printf '"$hooks/autostart.d/%s" &\n' "$hook"
        done
        printf '%s\n' 'wait'
      } >"$headless_autostart"
      chmod 700 -- "$headless_autostart"
      {
        printf '%s\n' 's/^plugins = \\$/plugins = stipc \\/'
        printf '%s\n' "s#^scottland_hooks = .*#scottland_hooks = sh -c 'exec \"\$SCOTTLAND_HEADLESS_DIR/headless-autostart\"'#"
        # A protocol control: same clients/config/stock Wayfire, without Scottland's
        # scene transforms or input handlers. Autostart still records its environment.
        if ((stock)); then printf '%s\n' '/^  scottland \\$/d'; fi
        # No override exercises shipped defaults; 0 explicitly tests the fallback halo.
        if [[ $test_goo == 1 || $test_goo == 0 ]]; then
          goo_value=false; [[ $test_goo == 1 ]] && goo_value=true
          printf '%s\n' '/^goo =/d' "/^\[scottland\]/a goo = $goo_value"
        fi
      } >"$dir/config-edit.sed"
      export SCOTTLAND_CONFIG_OUTPUT=$dir/wayfire.ini SCOTTLAND_CONFIG_EDIT=$dir/config-edit.sed
      record_start_stage generate-config
      "$hooks/libexec/scottland-build-config" >/dev/null
      if [[ $test_gles == 2 || $test_gles == unsupported || $test_gles == no-derivatives ]]; then
        export MESA_GLES_VERSION_OVERRIDE=2.0
        export MESA_EXTENSION_OVERRIDE="-GL_EXT_color_buffer_float -GL_EXT_color_buffer_half_float -GL_OES_texture_half_float -GL_OES_texture_half_float_linear"
        if [[ $test_gles == unsupported ]]; then
          MESA_EXTENSION_OVERRIDE+=" -GL_OES_texture_float"
        elif [[ $test_gles == no-derivatives ]]; then
          MESA_EXTENSION_OVERRIDE+=" -GL_OES_standard_derivatives"
        fi
      fi
      record_start_stage launch-wayfire
      if [[ -n $wrapper_received_path ]]; then
        validate_test_wrapper "$wrapper_received_path" "$wrapper_received_identity" || exit 2
        compositor_command=("$wrapper_received_path" wayfire)
      fi
      WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=$test_outputs \
        WAYFIRE_PLUGIN_PATH="$repo/build" WAYFIRE_PLUGIN_XML_PATH="$repo/core/plugin/metadata:/usr/share/wayfire/metadata" \
        python3 "$repo/tests/headless-owner.py" launch "$dir" -- \
        setsid ${private_bus:+dbus-run-session --} "${debugger[@]}" "${preload[@]}" \
        "${compositor_command[@]}" -c "$dir/wayfire.ini" >"$dir/wayfire.log" 2>&1 </dev/null &
      echo $! >"$dir/pid"
    )
    record_start_stage wait-for-socket
    for _ in $(seq 100); do
      name=$(sed -n 's/.*Using socket name \(wayland-[0-9]*\).*/\1/p' "$dir/wayfire.log")
      env_file=$session_dir/$name.env
      [[ -n $name && -f $env_file && ! -L $env_file && -s $env_file ]] && break
      sleep 0.1
    done
    [[ -n ${name:-} ]] || { echo "headless Wayfire didn't publish a socket name; see $dir/wayfire.log" >&2; exit 1; }
    record_start_stage validate-session
    env_file=$session_dir/$name.env
    [[ -f $env_file && ! -L $env_file && -s $env_file ]] || {
      echo "headless session environment record is missing or redirected: $env_file; see $dir/wayfire.log" >&2
      exit 1
    }
    if ! signature=$(read_session_signature "$env_file"); then
      echo 'headless session signature is invalid; preserving runtime and scratch' >&2
      exit 1
    fi
    if ((shim_expected)); then
      [[ $signature =~ ^scottland_[A-Za-z0-9_-]+$ ]] || {
        echo 'headless shim session signature is missing or invalid; preserving runtime and scratch' >&2
        exit 1
      }
      printf 'shim\n%s\n%s\n' "$name" "$signature" >"$session_mode_record"
    else
      printf 'plain\n%s\n%s\n' "$name" "$signature" >"$session_mode_record"
    fi
    chmod 600 -- "$session_mode_record"
    # The debugger/private-bus wrapper can exit independently. Retain the actual
    # compositor identity so stop still reaps our inferior in that case.
    record_start_stage record-compositor
    env_file=$session_dir/$name.env
    python3 - "$env_file" "$dir/compositor.pid" <<'PY'
import pathlib, socket, struct, sys
entries = pathlib.Path(sys.argv[1]).read_bytes().split(b'\0')
endpoint = next(e.split(b'=', 1)[1] for e in entries if e.startswith(b'WAYFIRE_SOCKET='))
with socket.socket(socket.AF_UNIX) as peer:
    peer.settimeout(2)
    peer.connect(endpoint.decode())
    pid, _, _ = struct.unpack('3i', peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
pathlib.Path(sys.argv[2]).write_text(str(pid) + '\n')
PY
    echo "$name" >"$dir/display"
    sleep 1
    record_start_stage ready
    echo "headless Scottland on $name (hooks: ${started[*]})"
    ;;
  run)
    shift
    exec "$exec_tool" --display "$(display)" -- "$@"
    ;;
  ipc)
    shift
    exec "$exec_tool" --display "$(display)" -- python3 "$repo/tests/wfipc.py" "$@"
    ;;
  stop)
    # A new launch records custody before the compositor can exec. Its guardian
    # can reap the owned subtree even if neither env nor shim markers appeared.
    # Never fall back to bare-PID cleanup after a guardian receipt/refusal.
    if [[ -e $dir/launch-owner.json || -L $dir/launch-owner.json || -S $dir/owner.sock ]]; then
      if [[ -f $dir/display ]]; then
        name=$(cat "$dir/display")
        pid_file="$session_dir/$name.color-scheme.pid"
        helper=$(sed -n 1p "$pid_file" 2>/dev/null || true)
        if [[ $helper =~ ^[0-9]+$ ]] && {
          process_owns_session "$helper" "$name" "$session_dir" scottland-color-scheme ||
            process_owns_session "$helper" "$name" "$session_dir" scottland-display
        }; then
          if [[ $(ps -o pgid= -p "$helper" | tr -d ' ') == "$helper" ]]; then
            kill -- "-$helper" 2>/dev/null || true
          else
            kill "$helper" 2>/dev/null || true
          fi
          for _ in $(seq 20); do
            kill -0 "$helper" 2>/dev/null || break
            sleep 0.1
          done
          if kill -0 "$helper" 2>/dev/null; then
            kill -9 "$helper" 2>/dev/null || true
            for _ in $(seq 20); do
              kill -0 "$helper" 2>/dev/null || break
              sleep 0.1
            done
          fi
        fi
      fi
      python3 "$repo/tests/headless-owner.py" stop "$dir" || exit 2
      echo 'stopped recorded headless launch subtree; retaining scratch for outer cleanup'
      exit 0
    fi
    if [[ $isolation == 1 ]]; then
      if [[ ! -f $dir/display ]]; then
        [[ -e $dir || -L $dir ]] || exit 0
        [[ -d $dir && ! -L $dir && $(stat -c '%u:%a' -- "$dir") == "$(id -u):700" ]] || {
          echo 'isolated headless directory changed; refusing cleanup' >&2; exit 2;
        }
        [[ -f $session_mode_record && ! -L $session_mode_record ]] || {
          echo 'headless session mode is missing or redirected; preserving scratch' >&2; exit 2;
        }
        session_mode=$(sed -n '1p' "$session_mode_record")
        expected_display=$(sed -n '2p' "$session_mode_record")
        expected_signature=$(sed -n '3p' "$session_mode_record")
        case $session_mode in
          plain-pending|shim-pending) ;;
          plain)
            [[ $expected_display =~ ^wayland-[0-9]+$ ]] || {
              echo 'headless partial session display is invalid; preserving runtime and scratch' >&2; exit 2;
            }
            validate_session_environment "$expected_display" "$expected_signature" || exit 2
            ;;
          shim)
            [[ $expected_display =~ ^wayland-[0-9]+$ ]] || {
              echo 'headless partial shim display is invalid; preserving runtime and scratch' >&2; exit 2;
            }
            stop_recorded_shim "$expected_display" "$expected_signature" || exit 2
            ;;
          *)
            echo 'headless session mode is invalid; preserving runtime and scratch' >&2; exit 2
            ;;
        esac
        if [[ $session_mode == plain || $session_mode == shim ]]; then
          name=$expected_display
          stop_color_scheme_watcher || exit 2
        fi
        if [[ -e $dir/pid || -L $dir/pid ]]; then
          [[ -f $dir/pid && ! -L $dir/pid && -f $dir/wayfire.ini && ! -L $dir/wayfire.ini ]] || {
            echo 'isolated startup ownership record changed; preserving its scratch directory' >&2; exit 2;
          }
          pid=$(cat "$dir/pid")
          [[ $pid =~ ^[0-9]+$ ]] || {
            echo 'isolated startup PID is invalid; preserving its scratch directory' >&2; exit 2;
          }
          if process_group_uses_config "$pid" "$dir/wayfire.ini"; then
            kill -- "-$pid" 2>/dev/null || true
            for _ in $(seq 30); do
              process_group_uses_config "$pid" "$dir/wayfire.ini" || break
              sleep 0.1
            done
            if process_group_uses_config "$pid" "$dir/wayfire.ini"; then
              kill -9 -- "-$pid" 2>/dev/null || true
              process_group_uses_config "$pid" "$dir/wayfire.ini" && {
                echo 'isolated startup process did not exit; preserving its scratch directory' >&2; exit 2;
              }
            fi
          elif kill -0 -- "-$pid" 2>/dev/null; then
            echo 'isolated startup process group is not owned by this config; refusing cleanup' >&2; exit 2
          fi
        elif [[ -e $dir/wayfire.ini || -L $dir/wayfire.ini ]]; then
          echo 'isolated config exists without its owner PID; preserving scratch' >&2; exit 2
        fi
        if [[ $session_mode == plain || $session_mode == shim ]]; then
          rm -f -- "$session_dir/$expected_display.env" "$session_dir/$expected_display.lua.fifo"
        fi
        echo 'stopped partial headless Scottland; retaining owned scratch for outer cleanup'
        exit 0
      fi
      [[ -f $dir/display ]] || exit 0
      [[ -d $dir && ! -L $dir && $(stat -c '%u:%a' -- "$dir") == "$(id -u):700" && \
         -d $session_dir && ! -L $session_dir && \
         $(stat -c '%u:%a' -- "$session_dir") == "$(id -u):700" ]] || {
        echo 'isolated headless ownership directory changed; refusing cleanup' >&2; exit 2;
      }
      [[ -f $dir/display && ! -L $dir/display && -f $dir/pid && ! -L $dir/pid && \
         -f $dir/wayfire.ini && ! -L $dir/wayfire.ini && \
         ( ! -e $dir/compositor.pid || ( -f $dir/compositor.pid && ! -L $dir/compositor.pid ) ) ]] || {
        echo 'isolated process ownership records changed; refusing cleanup' >&2; exit 2;
      }
    elif [[ ! -f $dir/display ]]; then
      [[ -f $session_mode_record && ! -L $session_mode_record ]] || {
        echo 'headless session mode is missing or redirected; preserving runtime and scratch' >&2
        exit 2
      }
      session_mode=$(sed -n '1p' "$session_mode_record")
      expected_display=$(sed -n '2p' "$session_mode_record")
      expected_signature=$(sed -n '3p' "$session_mode_record")
      case $session_mode in
        plain-pending|shim-pending) ;;
        plain)
          [[ $expected_display =~ ^wayland-[0-9]+$ ]] || {
            echo 'headless partial session display is invalid; preserving runtime and scratch' >&2
            exit 2
          }
          validate_session_environment "$expected_display" "$expected_signature" || exit 2
          ;;
        shim)
          [[ $expected_display =~ ^wayland-[0-9]+$ ]] || {
            echo 'headless partial shim display is invalid; preserving runtime and scratch' >&2
            exit 2
          }
          stop_recorded_shim "$expected_display" "$expected_signature" || exit 2
          ;;
        *)
          echo 'headless session mode is invalid; preserving runtime and scratch' >&2
          exit 2
          ;;
      esac
      if [[ $session_mode == plain || $session_mode == shim ]]; then
        name=$expected_display
        stop_color_scheme_watcher || exit 2
      fi
      if [[ -f $dir/pid ]]; then
        pid=$(cat "$dir/pid")
        if [[ $pid =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
          wayfire_process_is_ours "$pid" || { echo 'partial headless PID is not this run; refusing to kill it' >&2; exit 1; }
          group=$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d ' ' || true)
          if [[ $group == "$pid" ]]; then
            kill -- "-$pid" 2>/dev/null || true
          else
            for child in $(ps -o pid= --ppid "$pid" 2>/dev/null); do kill "$child" 2>/dev/null || true; done
            kill "$pid" 2>/dev/null || true
          fi
          for _ in $(seq 30); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
          kill -9 "$pid" 2>/dev/null || true
          [[ $group != "$pid" ]] || kill -9 -- "-$pid" 2>/dev/null || true
        fi
      fi
      if [[ $session_mode == plain || $session_mode == shim ]]; then
        rm -f -- "$session_dir/$expected_display.env" "$session_dir/$expected_display.lua.fifo"
      fi
      echo 'stopped partial headless session; retaining owned scratch for outer cleanup'
      exit 0
    fi
    name=$(display)
    [[ -f $session_mode_record && ! -L $session_mode_record ]] || {
      echo 'headless session mode is missing or redirected; preserving runtime and scratch' >&2
      exit 2
    }
    session_mode=$(sed -n '1p' "$session_mode_record")
    expected_display=$(sed -n '2p' "$session_mode_record")
    expected_signature=$(sed -n '3p' "$session_mode_record")
    [[ $expected_display == "$name" ]] || {
      echo 'headless session mode display does not match the started session; preserving runtime and scratch' >&2
      exit 2
    }
    case $session_mode in
      plain) validate_session_environment "$name" "$expected_signature" || exit 2 ;;
      shim) stop_recorded_shim "$name" "$expected_signature" || exit 2 ;;
      *)
        echo 'headless session mode is incomplete or invalid; preserving runtime and scratch' >&2
        exit 2
        ;;
    esac
    # Stop the Display watcher before Wayfire. Its private process group owns every monitor child.
    stop_color_scheme_watcher || exit 2
    # Stop the remaining session helpers by their pid files, then Wayfire.
    if [[ $isolation == 1 ]]; then
      pid_file="$session_dir/$name.widget-bus.pid"
      if [[ -f $pid_file && ! -L $pid_file ]]; then
        helper=$(sed -n 1p "$pid_file" 2>/dev/null || true)
        if [[ $helper =~ ^[0-9]+$ ]] && process_owns_session "$helper" "$name" "$session_dir" scottland-widget-bus; then
          kill "$helper" 2>/dev/null || true
          for _ in $(seq 20); do
            process_owns_session "$helper" "$name" "$session_dir" scottland-widget-bus || break
            sleep 0.1
          done
          if process_owns_session "$helper" "$name" "$session_dir" scottland-widget-bus; then
            kill -9 "$helper" 2>/dev/null || true
            process_owns_session "$helper" "$name" "$session_dir" scottland-widget-bus && {
              echo 'isolated widget bus did not exit; preserving scratch directory' >&2; exit 2;
            }
          fi
        fi
      fi
    else
    for pid_file in "$session_dir/$name.lua.pid" "$session_dir/$name.widget-bus.pid"; do
      helper=$(sed -n 1p "$pid_file" 2>/dev/null || true)
      if [[ $helper =~ ^[0-9]+$ ]] && session_process_is_ours "$helper" "$name" && \
         grep -qa -e scottland-color-scheme -e scottland-display -e lua -e scottland-widget-bus "/proc/$helper/cmdline" 2>/dev/null; then
        if [[ $(ps -o pgid= -p "$helper" | tr -d ' ') == "$helper" ]]; then kill -- "-$helper" 2>/dev/null; else kill "$helper" 2>/dev/null; fi
      fi
      rm -f "$pid_file"
    done
    fi
    pid=$(cat "$dir/pid")
    compositor=$(cat "$dir/compositor.pid" 2>/dev/null || true)
    if [[ $isolation == 1 ]]; then
      [[ $pid =~ ^[0-9]+$ && ( -z $compositor || $compositor =~ ^[0-9]+$ ) ]] || {
        echo 'isolated process IDs are invalid; preserving scratch' >&2; exit 2;
      }
      config="$dir/wayfire.ini"
      launcher_owned=0; compositor_owned=0; owned_group=0
      if [[ $pid =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
        process_uses_config "$pid" "$config" || {
          echo 'isolated launcher identity changed; refusing cleanup' >&2; exit 2;
        }
        launcher_owned=1
      fi
      if [[ $compositor =~ ^[0-9]+$ ]] && kill -0 "$compositor" 2>/dev/null; then
        process_uses_config "$compositor" "$config" wayfire && compositor_owned=1
      fi
      if ((launcher_owned)); then
        group=$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d ' ' || true)
        if [[ $group == "$pid" ]]; then owned_group=1; fi
      else
        group=
      fi
      if ((compositor_owned)); then
        compositor_group=$(ps -o pgid= -p "$compositor" 2>/dev/null | tr -d ' ' || true)
        [[ $compositor_group != "$pid" ]] || owned_group=1
      fi
      if ((owned_group)); then kill -- "-$pid" 2>/dev/null || true; fi
      if (( launcher_owned )); then
        [[ $group == "$pid" ]] || kill "$pid" 2>/dev/null || true
      fi
      if ((compositor_owned)) && [[ $compositor_group != "$pid" ]]; then kill "$compositor" 2>/dev/null || true; fi
      for _ in $(seq 30); do
        alive=0
        if ((launcher_owned)) && process_uses_config "$pid" "$config"; then alive=1; fi
        if ((compositor_owned)) && process_uses_config "$compositor" "$config" wayfire; then alive=1; fi
        ((alive == 0)) && break
        sleep 0.1
      done
      if ((launcher_owned)) && process_uses_config "$pid" "$config"; then kill -9 "$pid" 2>/dev/null || true; fi
      if ((compositor_owned)) && process_uses_config "$compositor" "$config" wayfire; then kill -9 "$compositor" 2>/dev/null || true; fi
      if ((launcher_owned)) && process_uses_config "$pid" "$config" || \
         ((compositor_owned)) && process_uses_config "$compositor" "$config" wayfire || \
         ((owned_group)) && kill -0 -- "-$pid" 2>/dev/null; then
        echo 'isolated process did not exit; preserving its scratch directory' >&2; exit 2
      fi
      if [[ $pid =~ ^[0-9]+$ ]] && kill -0 -- "-$pid" 2>/dev/null; then
        echo 'isolated process group remains; preserving its scratch directory' >&2; exit 2
      fi
    else
      if [[ $compositor =~ ^[0-9]+$ ]] && process_uses_config "$compositor" "$dir/wayfire.ini" wayfire; then
        kill "$compositor" 2>/dev/null || true
      else compositor=; fi
      # setsid gives this harness its own group. Include the debugger's inferior,
      # not only dbus-run-session's immediate child, when stopping --gdb sessions.
      group=$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d ' ' || true)
      if [[ $group == "$pid" ]]; then
        kill -- "-$pid" 2>/dev/null || true
      else
        for child in $(ps -o pid= --ppid "$pid" 2>/dev/null); do kill "$child" 2>/dev/null || true; done
      fi
      kill "$pid" 2>/dev/null || true
      for _ in $(seq 30); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
      kill -9 "$pid" 2>/dev/null || true  # Wayfire can hang on SIGTERM with no outputs
      [[ $group != "$pid" ]] || kill -9 -- "-$pid" 2>/dev/null || true
      [[ -z $compositor ]] || kill -9 "$compositor" 2>/dev/null || true
    fi
    if [[ $isolation == 1 ]]; then
      rm -f -- "$session_dir/$name.env" "$session_dir/$name.lua.fifo" \
        "$session_dir/$name.color-scheme.pid" "$session_dir/$name.widget-bus.pid"
    else
      rm -f -- "$session_dir/$name.env" "$session_dir/$name.lua.fifo" \
        "$session_dir/$name.hyprland-started"
    fi
    echo "stopped headless Scottland on $name; retaining owned scratch for outer cleanup"
    ;;
  *)
    sed -n '2,15p' "$0"; exit 1
    ;;
esac
