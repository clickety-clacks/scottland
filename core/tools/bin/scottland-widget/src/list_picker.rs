use scottland::session;
use scottland_widget::focused_output_for;
use std::ffi::{OsStr, OsString};
use std::fs;
use std::io::{self, Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::process::{Command, Stdio};

const QML: &str = include_str!("list_picker.qml");
const USAGE: &str = "usage: scottland-widget select-list [--show-empty] [--prompt TEXT]";

pub fn run(args: impl Iterator<Item = OsString>) -> u8 {
    match select(args) {
        Ok(status) => status,
        Err(error) => {
            eprintln!("scottland-list-picker: {error}");
            2
        }
    }
}

fn select(mut args: impl Iterator<Item = OsString>) -> Result<u8, String> {
    let mut show_empty = false;
    let mut prompt = OsString::new();
    while let Some(arg) = args.next() {
        match arg.to_str() {
            Some("--show-empty") => show_empty = true,
            Some("--prompt") => {
                prompt = args.next().ok_or("--prompt requires text")?;
            }
            Some("--help" | "-h") => {
                println!("{USAGE}");
                return Ok(0);
            }
            _ => return Err(USAGE.to_owned()),
        }
    }

    let mut input = Vec::new();
    io::stdin()
        .read_to_end(&mut input)
        .map_err(|error| error.to_string())?;
    let text = std::str::from_utf8(&input)
        .map_err(|error| format!("stdin is not valid UTF-8: {error}"))?;
    let entries: Vec<&str> = text
        .split_inclusive('\n')
        .map(|entry| {
            entry
                .strip_suffix('\n')
                .map_or(entry, |line| line.strip_suffix('\r').unwrap_or(line))
        })
        .collect();
    if entries.is_empty() && !show_empty {
        return Ok(1);
    }

    let session = session::current(None).map_err(|error| error.to_string())?;
    if let Some(socket) = std::env::var_os("WAYFIRE_SOCKET").filter(|socket| !socket.is_empty()) {
        if session.wayfire_socket() != Some(Path::new(&socket)) {
            return Err(
                "the caller's Wayfire socket does not identify a running Scottland session".into(),
            );
        }
    }
    let output = focused_output_for(&session)?;
    let runtime = session
        .var("XDG_RUNTIME_DIR")
        .filter(|dir| !dir.is_empty())
        .map(Path::new)
        .ok_or("XDG_RUNTIME_DIR is unavailable")?;
    let directory = tempfile::Builder::new()
        .prefix("scottland-list-picker-")
        .permissions(fs::Permissions::from_mode(0o700))
        .tempdir_in(runtime)
        .map_err(|error| format!("could not create a private picker directory: {error}"))?;
    let input_path = directory.path().join("entries.json");
    let result_path = directory.path().join("selection");
    let ready_path = directory.path().join("ready");
    let shell = directory.path().join("shell.qml");
    let encoded = serde_json::to_vec(&entries).map_err(|error| error.to_string())?;
    fs::write(&input_path, encoded)
        .and_then(|_| fs::write(&result_path, ""))
        .and_then(|_| fs::write(&ready_path, ""))
        .and_then(|_| fs::write(&shell, QML))
        .map_err(|error| format!("could not write picker files: {error}"))?;
    let quickshell = session
        .var("PATH")
        .into_iter()
        .flat_map(std::env::split_paths)
        .map(|path| path.join("qs"))
        .find(|path| path.is_file())
        .ok_or("qs (Quickshell) was not found in the selected session")?;
    let result = Command::new(quickshell)
        .args([OsStr::new("-n"), OsStr::new("-p"), shell.as_os_str()])
        .env_clear()
        .envs(&session.env)
        .env("SCOTTLAND_LIST_PICKER_INPUT", &input_path)
        .env("SCOTTLAND_LIST_PICKER_RESULT", &result_path)
        .env("SCOTTLAND_LIST_PICKER_READY", &ready_path)
        .env("SCOTTLAND_LIST_PICKER_PROMPT", prompt)
        .env("SCOTTLAND_LIST_PICKER_OUTPUT", output)
        .env(
            "SCOTTLAND_LIST_PICKER_SHOW_EMPTY",
            if show_empty { "1" } else { "0" },
        )
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .output()
        .map_err(|error| format!("could not launch Quickshell: {error}"))?;
    let presented = fs::read_to_string(&ready_path).map_err(|error| error.to_string())? == "ready";
    if !result.status.success() || !presented {
        if !result.stderr.is_empty() {
            return Err(String::from_utf8_lossy(&result.stderr)
                .trim_end()
                .to_owned());
        }
        if !presented {
            return Err("the picker surface was not presented".into());
        }
        return Err(format!("Quickshell exited with {}", result.status));
    }

    let selected = fs::read_to_string(&result_path).map_err(|error| error.to_string())?;
    if selected.is_empty() {
        let _ = io::stderr().write_all(&result.stderr);
        return Ok(1);
    }
    let index = selected
        .trim()
        .parse::<usize>()
        .map_err(|_| "Quickshell returned an invalid selection")?;
    let entry = entries
        .get(index)
        .ok_or("Quickshell returned an out-of-range selection")?;
    writeln!(io::stdout().lock(), "{entry}").map_err(|error| error.to_string())?;
    Ok(0)
}
