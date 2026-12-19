use crate::clipboard_labels::displays;
use crate::clipboard_protocol::{Operation, Reader, call, put_field};
use scottland_widget::request_wayfire;
use serde_json::json;
use std::env;
use std::ffi::{OsStr, OsString};
use std::fs;
use std::io::{self, Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

const USAGE: &str = "usage: scottland-clipboard history [--paste|--open] | clear | copy-text [--copy-only] | copy-file PATH MIME [--copy-only]";
const HISTORY_PROMPT: &str = "Clipboard history";

enum View {
    Copy,
    Paste,
    Open,
}

enum Action {
    History(View),
    Clear,
    CopyText(bool),
    CopyFile(PathBuf, String, bool),
    Snapshot,
    Release(u64),
    TypeText { target: u64, snapshot: u64 },
    Focus,
    Help,
}

pub fn run(args: impl Iterator<Item = OsString>) -> u8 {
    let action = match parse(args.collect()) {
        Some(Action::Help) => {
            println!("{USAGE}");
            return 0;
        }
        Some(action) => action,
        None => {
            eprintln!("{USAGE}");
            return 2;
        }
    };
    match execute(action) {
        Ok(()) => 0,
        Err(error) => {
            eprintln!(
                "scottland-clipboard: {}",
                error.lines().next().unwrap_or("clipboard operation failed")
            );
            1
        }
    }
}

fn parse(args: Vec<OsString>) -> Option<Action> {
    let (command, options) = args.split_first()?;
    let marker = options.iter().position(|option| option == "--");
    let flags = &options[..marker.unwrap_or(options.len())];
    if ["--help", "-h"].contains(&command.to_str()?)
        || flags
            .iter()
            .any(|option| option == "--help" || option == "-h")
    {
        return Some(Action::Help);
    }
    match command.to_str()? {
        "history" => match options {
            [] => Some(Action::History(View::Copy)),
            [flag] if flag == "--paste" => Some(Action::History(View::Paste)),
            [flag] if flag == "--open" => Some(Action::History(View::Open)),
            _ => None,
        },
        "clear" if options.is_empty() => Some(Action::Clear),
        "copy-text" if options.iter().all(|flag| flag == "--copy-only") => {
            Some(Action::CopyText(!options.is_empty()))
        }
        "copy-file" => {
            let mut positional: Vec<_> = flags
                .iter()
                .filter(|value| *value != "--copy-only")
                .collect();
            if let Some(marker) = marker {
                positional.extend(&options[marker + 1..]);
            }
            let [path, mime] = positional.as_slice() else {
                return None;
            };
            Some(Action::CopyFile(
                PathBuf::from(path),
                mime.to_str()?.to_owned(),
                flags.iter().any(|option| option == "--copy-only"),
            ))
        }
        "snapshot" if options.is_empty() => Some(Action::Snapshot),
        "release" => {
            let [snapshot] = options else { return None };
            Some(Action::Release(snapshot.to_str()?.parse().ok()?))
        }
        "type-text" => {
            let mut snapshot = None;
            let mut target = None;
            let mut options = options.iter();
            while let Some(flag) = options.next() {
                let value = options.next()?.to_str()?.parse().ok()?;
                match flag.to_str()? {
                    "--snapshot" => snapshot = Some(value),
                    "--target" => target = Some(value),
                    _ => return None,
                }
            }
            Some(Action::TypeText {
                target: target?,
                snapshot: snapshot?,
            })
        }
        "focused-target" if options.is_empty() => Some(Action::Focus),
        _ => None,
    }
}

fn execute(action: Action) -> Result<(), String> {
    match action {
        Action::Help => unreachable!(),
        Action::History(view) => history(view),
        Action::Clear => clear(),
        Action::CopyText(copy_only) => {
            let bytes = text_input()?;
            copy(Operation::CopyText, copy_only, None, &bytes)
        }
        Action::CopyFile(path, mime, copy_only) => {
            let bytes = fs::read(path).map_err(|error| error.to_string())?;
            copy(
                Operation::CopyFile,
                copy_only,
                Some(mime.as_bytes()),
                &bytes,
            )
        }
        Action::Snapshot => {
            let response = call(Operation::Snapshot, &[])?;
            let mut reader = Reader::new(&response);
            let snapshot = reader.u64()?;
            reader.finish()?;
            println!("{snapshot}");
            Ok(())
        }
        Action::Release(snapshot) => call(Operation::Release, &snapshot.to_be_bytes()).map(drop),
        Action::TypeText { target, snapshot } => {
            require_target(Some(target))?;
            let text = text_input()?;
            let mut request = target.to_be_bytes().to_vec();
            request.extend(snapshot.to_be_bytes());
            put_field(&mut request, &text)?;
            call(Operation::TypeText, &request).map(drop)
        }
        Action::Focus => {
            println!("{}", require_target(None)?);
            Ok(())
        }
    }
}

fn text_input() -> Result<Vec<u8>, String> {
    let mut bytes = Vec::new();
    io::stdin()
        .read_to_end(&mut bytes)
        .map_err(|error| error.to_string())?;
    std::str::from_utf8(&bytes).map_err(|_| "stdin is not valid UTF-8 text")?;
    Ok(bytes)
}

fn require_target(expected: Option<u64>) -> Result<u64, String> {
    let socket = env::var_os("WAYFIRE_SOCKET")
        .filter(|path| !path.is_empty())
        .ok_or("the Scottland compositor session is unavailable")?;
    let reply = request_wayfire(
        Path::new(&socket),
        "scottland/desktop-model",
        json!({"slice":"desktop"}),
    )?;
    let mut windows = reply["windows"].as_array().into_iter().flatten();
    let mut focused = windows.by_ref().filter(|window| window["focused"] == true);
    let current = focused
        .next()
        .and_then(|window| window["id"].as_u64())
        .filter(|_| focused.next().is_none())
        .ok_or("there is no focused app window")?;
    if expected.is_some_and(|expected| expected != current) {
        return Err("the app focused before the picker is no longer focused".into());
    }
    Ok(current)
}

fn copy(
    operation: Operation,
    copy_only: bool,
    mime: Option<&[u8]>,
    data: &[u8],
) -> Result<(), String> {
    let target = if copy_only { 0 } else { require_target(None)? };
    let mut payload = vec![copy_only.into()];
    payload.extend(target.to_be_bytes());
    if let Some(mime) = mime {
        put_field(&mut payload, mime)?;
    }
    put_field(&mut payload, data)?;
    call(operation, &payload).map(drop)
}

struct Entry<'a> {
    id: u64,
    mime: &'a str,
    bytes: &'a [u8],
}

fn history(view: View) -> Result<(), String> {
    let target = matches!(view, View::Paste)
        .then(|| require_target(None))
        .transpose()?;
    let response = call(Operation::List, &[])?;
    let mut reader = Reader::new(&response);
    let count = reader.u32()?;
    let mut rows = Vec::new();
    for _ in 0..count {
        let id = reader.u64()?;
        let mime = std::str::from_utf8(reader.field()?).map_err(|error| error.to_string())?;
        rows.push(Entry {
            id,
            mime,
            bytes: reader.field()?,
        });
    }
    reader.finish()?;
    let labels = displays(rows.iter().map(|row| (row.mime, row.bytes)));
    let input: String = labels.iter().map(|label| format!("{label}\n")).collect();
    let result = picker(&["--prompt", "Search clipboard history"], input.as_bytes())?;
    if !result.status.success() {
        return Err(detail(&result).unwrap_or("selection cancelled").to_owned());
    }
    let choice = std::str::from_utf8(&result.stdout).map_err(|error| error.to_string())?;
    let index = labels
        .iter()
        .position(|label| label == choice.trim_end_matches('\n'))
        .ok_or("the list picker returned an unknown clipboard entry")?;
    let row = &rows[index];
    if matches!(view, View::Open) {
        return open_entry(row);
    }
    if let Some(target) = target {
        require_target(Some(target))?;
    }
    let mut payload = row.id.to_be_bytes().to_vec();
    payload.push(target.is_some().into());
    payload.extend(target.unwrap_or(0).to_be_bytes());
    call(Operation::Select, &payload).map(drop)
}

fn clear() -> Result<(), String> {
    call(Operation::Clear, &[])?;
    let failure = |reason| {
        format!("history was cleared but the empty history view could not be presented: {reason}")
    };
    let result = picker(&["--show-empty", "--prompt", HISTORY_PROMPT], &[]).map_err(failure)?;
    if result.status.code() == Some(1) && result.stdout.is_empty() {
        return Ok(());
    }
    Err(failure(detail(&result).map(str::to_owned).unwrap_or_else(
        || {
            format!(
                "picker exited with {} and {} stdout bytes",
                result.status,
                result.stdout.len()
            )
        },
    )))
}

fn detail(result: &Output) -> Option<&str> {
    std::str::from_utf8(&result.stderr).ok()?.lines().next()
}

fn picker(args: &[&str], data: &[u8]) -> Result<Output, String> {
    let executable = on_path("scottland-list-picker")
        .or_else(|| {
            let candidate = scottland::dirs::hooks_dir().join("libexec/scottland-list-picker");
            candidate.is_file().then_some(candidate)
        })
        .ok_or("scottland-list-picker is not installed")?;
    let mut child = Command::new(executable)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| error.to_string())?;
    let mut input = child.stdin.take().expect("piped input");
    std::thread::scope(|scope| {
        let writer = scope.spawn(move || input.write_all(data));
        let output = child
            .wait_with_output()
            .map_err(|error| error.to_string())?;
        let written = writer
            .join()
            .expect("clipboard writer only writes to a pipe");
        if output.status.success() {
            written.map_err(|error| error.to_string())?;
        }
        Ok(output)
    })
}

fn on_path(name: &str) -> Option<PathBuf> {
    env::var_os("PATH")
        .iter()
        .flat_map(env::split_paths)
        .map(|dir| dir.join(name))
        .find(|path| {
            fs::metadata(path).is_ok_and(|metadata| {
                metadata.is_file() && metadata.permissions().mode() & 0o111 != 0
            })
        })
}

fn open_entry(row: &Entry<'_>) -> Result<(), String> {
    let gio = on_path("gio").ok_or("the GLib gio command is not installed")?;
    let text = String::from_utf8_lossy(row.bytes);
    let text = text.trim();
    let web_url = row.mime == "text/plain;charset=utf-8"
        && !text.chars().any(char::is_whitespace)
        && text.split_once("://").is_some_and(|(scheme, rest)| {
            (scheme.eq_ignore_ascii_case("http") || scheme.eq_ignore_ascii_case("https"))
                && !rest.split(['/', '?', '#']).next().unwrap_or("").is_empty()
        });
    let location: OsString = if web_url {
        OsStr::new(text).into()
    } else {
        let mut payload = Vec::new();
        put_field(&mut payload, row.mime.as_bytes())?;
        put_field(&mut payload, row.bytes)?;
        String::from_utf8(call(Operation::TempFile, &payload)?)
            .map_err(|error| error.to_string())?
            .into()
    };
    Command::new(gio)
        .arg("open")
        .arg(location)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map(drop)
        .map_err(|error| error.to_string())
}
