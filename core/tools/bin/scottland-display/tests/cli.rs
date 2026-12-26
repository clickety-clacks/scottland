//! The command's user-visible text-size behavior with an isolated GSettings boundary.

use std::fs;
use std::io::{Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::UnixListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Output, Stdio};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread;
use std::time::{Duration, Instant};

static NEXT: AtomicU64 = AtomicU64::new(0);

unsafe extern "C" {
    fn kill(pid: i32, signal: i32) -> i32;
}

const BINARY: &str = env!("CARGO_BIN_EXE_scottland-display");
const SCHEMA: &str = "org.gnome.desktop.interface";
const KEY: &str = "text-scaling-factor";

struct Scratch {
    root: PathBuf,
    bin: PathBuf,
    home: PathBuf,
    hooks: PathBuf,
    calls: PathBuf,
    monitor_calls: PathBuf,
    state: PathBuf,
}

impl Scratch {
    fn new() -> Self {
        let root = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!(
            "scottland-display-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&root).expect("create unique scratch directory");

        let bin = root.join("bin");
        let home = root.join("home");
        let hooks = root.join("hooks");
        fs::create_dir(&bin).unwrap();
        fs::create_dir(&home).unwrap();
        fs::create_dir_all(hooks.join("libexec")).unwrap();
        let calls = root.join("calls");
        let monitor_calls = root.join("monitor-calls");
        let state = root.join("state");
        let fake = bin.join("gsettings");
        fs::write(
            &fake,
            r##"#!/bin/sh
set -eu
printf '%s\n' "$*" >>"$CALLS"
case "${FAIL_GSETTINGS:-}" in
  detail) echo 'fixture gsettings failure' >&2; exit 7 ;;
  silent) exit 7 ;;
  signal) kill -TERM "$$" ;;
esac
if [ "$1" = monitor ]; then
  printf '%s\n' "$$" >>"${MONITOR_PIDS:-/dev/null}"
  if [ -e "$XDG_RUNTIME_DIR/accent" ]; then
    while [ ! -e "$XDG_RUNTIME_DIR/change-appearance" ]; do sleep 0.05; done
  fi
  echo 'text-scaling-factor changed'
  exec sleep 120
fi
[ "$2" = "org.gnome.desktop.interface" ] || exit 64
[ "$3" = "text-scaling-factor" ] || exit 64
case "$1" in
  get)
    [ "$#" -eq 3 ] || exit 64
    if [ -f "$STATE_FILE" ]; then cat "$STATE_FILE"; else printf '1.0\n'; fi
    ;;
  set)
    [ "$#" -eq 4 ] || exit 64
    printf '%s\n' "$4" >"$STATE_FILE"
    ;;
  reset)
    [ "$#" -eq 3 ] || exit 64
    rm -f "$STATE_FILE"
    ;;
  *) exit 64 ;;
esac
"##,
        )
        .unwrap();
        let mut permissions = fs::metadata(&fake).unwrap().permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&fake, permissions).unwrap();

        for (name, body) in [
            ("busctl", "#!/bin/sh\nprintf 'u 0\\n'\n"),
            (
                "gdbus",
                "#!/bin/sh\nprintf 'gdbus %s\\n' \"$*\" >>\"$MONITOR_CALLS\"\nprintf '%s\\n' \"$$\" >>\"$MONITOR_PIDS\"\nexec sleep 120\n",
            ),
            (
                "inotifywait",
                "#!/bin/sh\nprintf 'inotifywait %s\\n' \"$*\" >>\"$MONITOR_CALLS\"\nprintf '%s\\n' \"$$\" >>\"$MONITOR_PIDS\"\nexec sleep 120\n",
            ),
        ] {
            let path = bin.join(name);
            fs::write(&path, body).unwrap();
            let mut permissions = fs::metadata(&path).unwrap().permissions();
            permissions.set_mode(0o755);
            fs::set_permissions(path, permissions).unwrap();
        }

        std::os::unix::fs::symlink(BINARY, hooks.join("libexec/scottland-display"))
            .expect("install the command in the session hook tree");
        std::os::unix::fs::symlink(BINARY, bin.join("scottland-display"))
            .expect("link the command into the fixture PATH");

        Self {
            root,
            bin,
            home,
            hooks,
            calls,
            monitor_calls,
            state,
        }
    }

    fn run(&self, args: &[&str]) -> Output {
        self.run_with_failure(args, "")
    }

    fn run_with_failure(&self, args: &[&str], failure: &str) -> Output {
        let mut paths = vec![self.bin.clone()];
        paths.extend(std::env::split_paths(
            &std::env::var_os("PATH").unwrap_or_default(),
        ));
        let path = std::env::join_paths(paths).unwrap();
        Command::new(BINARY)
            .args(args)
            .env("PATH", path)
            .env("HOME", &self.home)
            .env("SCOTTLAND_HOOKS", &self.hooks)
            .env("CALLS", &self.calls)
            .env("STATE_FILE", &self.state)
            .env("FAIL_GSETTINGS", failure)
            .output()
            .unwrap()
    }

    fn calls(&self) -> Vec<String> {
        fs::read_to_string(&self.calls)
            .unwrap_or_default()
            .lines()
            .map(str::to_string)
            .collect()
    }

    fn ghostty_config(&self) -> PathBuf {
        self.home.join(".config/ghostty/config")
    }

    fn monitor_pids(&self) -> Vec<i32> {
        fs::read_to_string(self.root.join("monitor-pids"))
            .unwrap_or_default()
            .lines()
            .filter_map(|line| line.parse().ok())
            .collect()
    }

    fn monitor_calls(&self) -> Vec<String> {
        fs::read_to_string(&self.monitor_calls)
            .unwrap_or_default()
            .lines()
            .map(str::to_string)
            .collect()
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.root);
    }
}

fn stdout(output: &Output) -> String {
    String::from_utf8_lossy(&output.stdout).into_owned()
}

fn stderr(output: &Output) -> String {
    String::from_utf8_lossy(&output.stderr).into_owned()
}

struct Watcher(Child);

impl Drop for Watcher {
    fn drop(&mut self) {
        let pid = self.0.id() as i32;
        if matches!(self.0.try_wait(), Ok(None)) {
            unsafe { kill(-pid, 15) };
        }
        let _ = self.0.wait();
    }
}

struct WaylandSocket {
    path: PathBuf,
    listening: Arc<AtomicBool>,
    accept_loop: Option<thread::JoinHandle<()>>,
}

impl WaylandSocket {
    fn new(path: PathBuf) -> Self {
        let listener = UnixListener::bind(&path).unwrap();
        listener.set_nonblocking(true).unwrap();
        let listening = Arc::new(AtomicBool::new(true));
        let accept_loop = {
            let listening = listening.clone();
            thread::spawn(move || {
                while listening.load(Ordering::Acquire) {
                    match listener.accept() {
                        Ok((mut stream, _)) => {
                            let _ = stream.set_read_timeout(Some(Duration::from_millis(250)));
                            let mut header = [0; 4];
                            if stream.read_exact(&mut header).is_ok() {
                                let length = u32::from_le_bytes(header) as usize;
                                if length <= 4 * 1024 * 1024 {
                                    let mut request = vec![0; length];
                                    if stream.read_exact(&mut request).is_ok() {
                                        let _ = stream.write_all(&2_u32.to_le_bytes());
                                        let _ = stream.write_all(b"{}");
                                    }
                                }
                            }
                        }
                        Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                            thread::sleep(Duration::from_millis(10));
                        }
                        Err(error) => panic!("fixture Wayland socket failed: {error}"),
                    }
                }
            })
        };
        Self {
            path,
            listening,
            accept_loop: Some(accept_loop),
        }
    }
}

impl Drop for WaylandSocket {
    fn drop(&mut self) {
        self.listening.store(false, Ordering::Release);
        if let Some(accept_loop) = self.accept_loop.take() {
            accept_loop.join().unwrap();
        }
        let _ = fs::remove_file(&self.path);
    }
}

fn launch_watcher(scratch: &Scratch) -> (Watcher, PathBuf, WaylandSocket) {
    let socket = WaylandSocket::new(scratch.root.join("wayland-0"));
    let session_dir = scratch.root.join("session");
    fs::create_dir(&session_dir).unwrap();
    fs::create_dir_all(scratch.home.join(".config/gooarchy")).unwrap();
    let monitor_log = scratch.root.join("monitor-pids");
    let mut paths = vec![scratch.bin.clone()];
    paths.extend(std::env::split_paths(
        &std::env::var_os("PATH").unwrap_or_default(),
    ));
    let path = std::env::join_paths(paths).unwrap();
    let child = Command::new(BINARY)
        .args(["color-scheme", "watch"])
        .env("PATH", path)
        .env("HOME", &scratch.home)
        .env("XDG_CONFIG_HOME", scratch.home.join(".config"))
        .env("XDG_RUNTIME_DIR", &scratch.root)
        .env("WAYLAND_DISPLAY", "wayland-0")
        .env("WAYFIRE_SOCKET", &socket.path)
        .env("SCOTTLAND_SESSION_DIR", &session_dir)
        .env("SCOTTLAND_HOOKS", &scratch.hooks)
        .env("CALLS", &scratch.calls)
        .env("MONITOR_PIDS", &monitor_log)
        .env("MONITOR_CALLS", &scratch.monitor_calls)
        .spawn()
        .unwrap();
    (
        Watcher(child),
        session_dir.join("wayland-0.color-scheme.pid"),
        socket,
    )
}

fn wait_for_monitors(scratch: &Scratch, watcher: &mut Watcher, count: usize) -> Vec<i32> {
    let deadline = Instant::now() + Duration::from_secs(8);
    loop {
        let pids = scratch.monitor_pids();
        if pids.len() >= count {
            return pids;
        }
        if let Some(status) = watcher.0.try_wait().unwrap() {
            panic!("watcher exited before starting all monitors: {status}");
        }
        assert!(
            Instant::now() < deadline,
            "monitor subprocesses did not start"
        );
        thread::sleep(Duration::from_millis(20));
    }
}

fn wait_for_watcher_cleanup(watcher: &mut Watcher, pid_file: &Path, monitor_pids: &[i32]) {
    let deadline = Instant::now() + Duration::from_secs(8);
    let status = loop {
        if let Some(status) = watcher.0.try_wait().unwrap() {
            break status;
        }
        assert!(Instant::now() < deadline, "watcher did not stop");
        thread::sleep(Duration::from_millis(20));
    };
    assert!(status.success(), "watcher shutdown failed: {status}");
    assert!(!pid_file.exists(), "watcher left a stale pid record");
    for pid in monitor_pids {
        assert!(
            !Path::new(&format!("/proc/{pid}")).exists(),
            "monitor subprocess {pid} survived watcher shutdown"
        );
    }
}

#[test]
fn documented_help_dispatch_succeeds_without_reading_settings() {
    let scratch = Scratch::new();

    for flag in ["--help", "-h", "help"] {
        let output = scratch.run(&[flag]);
        assert!(output.status.success(), "{flag}: {}", stderr(&output));
        assert!(stdout(&output).contains("usage: scottland-display text-size"));
        assert!(stderr(&output).is_empty());
    }
    assert!(scratch.calls().is_empty());
}

#[test]
fn cursor_size_command_reads_native_text_scale_and_has_no_helper_dependency() {
    let cursor = Scratch::new();
    let output = cursor.run(&["color-scheme", "cursor-size"]);
    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(stdout(&output), "24\n");
    assert!(
        cursor
            .calls()
            .iter()
            .any(|call| call == &format!("get {SCHEMA} {KEY}"))
    );
    assert!(!cursor.hooks.join("libexec/scottland-color-scheme").exists());
}

#[test]
fn show_reads_the_key_and_reports_the_unset_default() {
    let scratch = Scratch::new();
    let output = scratch.run(&["text-size"]);
    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(stdout(&output), "1.0\n");
    assert_eq!(scratch.calls(), [format!("get {SCHEMA} {KEY}")]);

    fs::write(&scratch.state, "1.5\n").unwrap();
    let output = scratch.run(&["text-size"]);
    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(stdout(&output), "1.5\n");
    assert_eq!(scratch.calls().len(), 2);
}

#[test]
fn set_writes_only_the_gsettings_key_and_preserves_user_config() {
    let scratch = Scratch::new();
    let config = scratch.ghostty_config();
    fs::create_dir_all(config.parent().unwrap()).unwrap();
    fs::write(&config, "font-size = 13\n").unwrap();

    let output = scratch.run(&["text-size", "set", "1.25"]);
    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(fs::read_to_string(&scratch.state).unwrap(), "1.25\n");
    assert_eq!(scratch.calls(), [format!("set {SCHEMA} {KEY} 1.25")]);
    assert_eq!(fs::read_to_string(config).unwrap(), "font-size = 13\n");
}

#[test]
fn out_of_range_and_non_numeric_values_are_rejected_without_writing() {
    let scratch = Scratch::new();
    fs::write(&scratch.state, "1.75\n").unwrap();

    for factor in ["4", "0.49", "NaN", "not-a-number"] {
        let output = scratch.run(&["text-size", "set", factor]);
        assert!(!output.status.success(), "accepted {factor}");
        assert!(stderr(&output).contains("0.5"), "{}", stderr(&output));
        assert!(stderr(&output).contains("3.0"), "{}", stderr(&output));
        assert_eq!(fs::read_to_string(&scratch.state).unwrap(), "1.75\n");
    }
    assert!(scratch.calls().is_empty());
}

#[test]
fn reset_unsets_the_key_so_show_returns_the_default() {
    let scratch = Scratch::new();
    fs::write(&scratch.state, "1.75\n").unwrap();

    let output = scratch.run(&["text-size", "reset"]);
    assert!(output.status.success(), "{}", stderr(&output));
    assert!(!scratch.state.exists());
    assert_eq!(scratch.calls(), [format!("reset {SCHEMA} {KEY}")]);

    let output = scratch.run(&["text-size"]);
    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(stdout(&output), "1.0\n");
    assert_eq!(scratch.calls().len(), 2);
}

#[test]
fn backend_failure_is_reported_instead_of_claiming_success() {
    let scratch = Scratch::new();
    for (failure, detail) in [
        ("detail", "fixture gsettings failure"),
        ("silent", "exit status 7"),
        ("signal", "terminated by signal"),
    ] {
        let output = scratch.run_with_failure(&["text-size", "set", "1.25"], failure);
        assert_eq!(output.status.code(), Some(1));
        assert_eq!(
            stderr(&output),
            format!("scottland-display: gsettings set failed: {detail}\n")
        );
    }
    assert_eq!(scratch.calls(), vec![format!("set {SCHEMA} {KEY} 1.25"); 3]);
    assert!(!scratch.state.exists());
}

#[test]
fn unsupported_arguments_are_rejected_before_calling_gsettings() {
    let scratch = Scratch::new();
    let output = scratch.run(&["text-size", "set", "1.25", "extra"]);
    assert!(!output.status.success());
    assert!(stderr(&output).contains("usage: scottland-display text-size"));
    for name in ["", "DP 1", "../DP-1", "é"] {
        let output = scratch.run(&["brightness", "--output", name, "--no-osd"]);
        assert_eq!(output.status.code(), Some(1));
        assert!(stderr(&output).contains("usage: scottland-display brightness"));
    }
    assert!(scratch.calls().is_empty());
}

#[test]
fn terminal_theme_push_without_a_theme_location_is_a_successful_noop() {
    let scratch = Scratch::new();
    let output = scratch.run(&["terminal-theme", "push"]);
    assert!(output.status.success(), "{}", stderr(&output));
    assert!(scratch.calls().is_empty());
    assert!(
        !scratch
            .hooks
            .join("libexec/scottland-color-scheme")
            .exists()
    );
}

#[test]
fn terminal_theme_push_rejects_malformed_arguments_before_session_io() {
    let scratch = Scratch::new();

    for args in [
        &["terminal-theme"][..],
        &["terminal-theme", "apply"][..],
        &["terminal-theme", "push", "extra"][..],
    ] {
        let output = scratch.run(args);
        assert!(!output.status.success(), "accepted {args:?}");
        assert!(stderr(&output).contains("usage: scottland-display"));
    }

    assert!(scratch.calls().is_empty());
}

#[test]
fn night_light_parse_errors_preserve_the_policy_status_without_session_io() {
    let scratch = Scratch::new();
    let output = scratch.run(&["night-light", "unsupported"]);

    assert_eq!(output.status.code(), Some(2));
    assert!(stdout(&output).is_empty());
    assert!(stderr(&output).contains("usage: scottland-display night-light"));
    assert!(scratch.calls().is_empty());
}

#[test]
fn sourced_session_environment_exports_the_cursor_size_from_its_session_tool() {
    let scratch = Scratch::new();
    let script =
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../session-env.d/10-cursor-size.sh");
    assert!(script.is_file());

    // The hook must use the Display binary belonging to this session's hooks
    // tree, even when another binary with the same name is available on PATH.
    let path_decoy = scratch.bin.join("scottland-display");
    fs::remove_file(&path_decoy).unwrap();
    let path_calls = scratch.root.join("path-display-calls");
    fs::write(
        &path_decoy,
        "#!/bin/sh\nprintf '%s\\n' \"$*\" >>\"$PATH_DISPLAY_CALLS\"\nprintf '99\\n'\n",
    )
    .unwrap();
    let mut permissions = fs::metadata(&path_decoy).unwrap().permissions();
    permissions.set_mode(0o755);
    fs::set_permissions(&path_decoy, permissions).unwrap();

    let mut paths = vec![scratch.bin.clone()];
    paths.extend(std::env::split_paths(
        &std::env::var_os("PATH").unwrap_or_default(),
    ));
    let path = std::env::join_paths(paths).unwrap();

    let output = Command::new("sh")
        .args([
            "-c",
            ". \"$CURSOR_SCRIPT\"; printf '%s\\n' \"${XCURSOR_SIZE-}\"",
        ])
        .env("CURSOR_SCRIPT", &script)
        .env("PATH", path)
        .env("SCOTTLAND_HOOKS", &scratch.hooks)
        .env("CALLS", &scratch.calls)
        .env("STATE_FILE", &scratch.state)
        .env("PATH_DISPLAY_CALLS", &path_calls)
        .output()
        .unwrap();
    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(stdout(&output), "24\n");
    assert!(!path_calls.exists(), "hook invoked Display through PATH");
}

#[test]
fn watcher_applies_events_and_reaps_monitors_when_its_wayland_session_ends() {
    let scratch = Scratch::new();
    let theme = scratch.home.join(".config/gooarchy/current-theme");
    fs::create_dir_all(&theme).unwrap();
    std::os::unix::fs::symlink("fixture-theme", theme.join("dark")).unwrap();

    // A session-matched signal receiver stands in for an open terminal.
    let mut terminal = Command::new("python3")
        .args([
            "-c",
            r#"
import pathlib, signal, sys
signal.signal(signal.SIGUSR2, lambda *_: pathlib.Path("reloaded").touch())
pathlib.Path("/proc/self/comm").write_text("ghostty")
print("ready", flush=True)
sys.stdin.read()
"#,
        ])
        .current_dir(&scratch.root)
        .env("WAYLAND_DISPLAY", "wayland-0")
        .env("XDG_RUNTIME_DIR", &scratch.root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut ready = [0; 6];
    terminal
        .stdout
        .take()
        .unwrap()
        .read_exact(&mut ready)
        .unwrap();
    assert_eq!(&ready, b"ready\n");
    let provider_dir = scratch.hooks.join("accent.d");
    fs::create_dir(&provider_dir).unwrap();
    let provider = provider_dir.join("fixture");
    fs::write(
        &provider,
        r##"#!/bin/sh
if [ "$1" = "--watch-paths" ]; then echo "$XDG_RUNTIME_DIR"; else cat "$XDG_RUNTIME_DIR/accent"; fi
"##,
    )
    .unwrap();
    fs::set_permissions(&provider, fs::Permissions::from_mode(0o755)).unwrap();
    fs::write(scratch.root.join("accent"), "#334455").unwrap();
    fs::write(
        scratch.bin.join("inotifywait"),
        r#"#!/bin/sh
echo "$$" >>"$MONITOR_PIDS"
case " $* " in
  *" --recursive "*) trigger=change-accent; path="$XDG_RUNTIME_DIR/accent" ;;
  *) trigger=change-theme; path="$XDG_CONFIG_HOME/gooarchy/current-theme/dark" ;;
esac
while [ ! -e "$XDG_RUNTIME_DIR/$trigger" ]; do sleep 0.05; done
echo "$path"
exec sleep 120
"#,
    )
    .unwrap();
    let (mut watcher, pid_file, socket) = launch_watcher(&scratch);
    let monitor_pids = wait_for_monitors(&scratch, &mut watcher, 4);
    assert!(pid_file.is_file());
    assert!(
        scratch
            .monitor_calls()
            .iter()
            .any(|call| call.starts_with("gdbus monitor --session"))
    );
    assert!(
        !scratch
            .calls()
            .iter()
            .any(|call| call == "monitor org.gnome.desktop.interface color-scheme")
    );

    let reload = scratch.root.join("reloaded");
    let palette = scratch.root.join("session/wayland-0.palette.json");
    for (event, color) in [
        ("change-appearance", "#778899"),
        ("change-accent", "#556677"),
    ] {
        fs::write(scratch.root.join("accent"), color).unwrap();
        fs::write(scratch.root.join(event), "").unwrap();
        let deadline = Instant::now() + Duration::from_secs(8);
        while !fs::read_to_string(&palette)
            .unwrap_or_default()
            .contains(color)
        {
            assert!(
                Instant::now() < deadline,
                "{event} did not update the palette"
            );
            thread::sleep(Duration::from_millis(20));
        }
        assert!(!reload.exists(), "{event} reloaded the terminal");
    }
    fs::write(scratch.root.join("accent"), "#abcdef").unwrap();
    fs::write(scratch.root.join("change-theme"), "").unwrap();
    let deadline = Instant::now() + Duration::from_secs(8);
    while !reload.exists() {
        assert!(
            Instant::now() < deadline,
            "theme event did not reload the terminal"
        );
        thread::sleep(Duration::from_millis(20));
    }
    assert!(fs::read_to_string(palette).unwrap().contains("#abcdef"));
    drop(terminal.stdin.take());
    assert!(terminal.wait().unwrap().success());

    fs::remove_file(&socket.path).unwrap();
    wait_for_watcher_cleanup(&mut watcher, &pid_file, &monitor_pids);
}

#[test]
fn watcher_stops_monitors_on_headless_process_group_termination() {
    let scratch = Scratch::new();
    let (mut watcher, pid_file, _socket) = launch_watcher(&scratch);
    let monitor_pids = wait_for_monitors(&scratch, &mut watcher, 3);
    assert!(pid_file.is_file());
    assert_eq!(unsafe { kill(-(watcher.0.id() as i32), 15) }, 0);
    wait_for_watcher_cleanup(&mut watcher, &pid_file, &monitor_pids);
}
