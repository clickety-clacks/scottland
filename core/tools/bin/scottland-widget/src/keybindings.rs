use crate::keybinding_labels::{BUTTONS, DEFAULT_LABELS, KEY_NAMES, PRETTY_OVERRIDES};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::env;
use std::ffi::OsString;
use std::fs;
use std::io::{Read, Write};
use std::os::unix::net::UnixStream;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Duration;

const USAGE: &str = "usage: scottland-keybindings [--print]";
const BINDING_PREFIXES: &[&str] = &[
    "repeatable_binding_",
    "release_binding_",
    "always_binding_",
    "binding_",
];

struct Binding {
    section: String,
    option: String,
    command: String,
    chords: Vec<String>,
    display: String,
}

pub fn run(args: impl Iterator<Item = OsString>) -> u8 {
    match run_command(args.collect()) {
        Ok(status) => status,
        Err(error) => {
            eprintln!("scottland-keybindings: {error}");
            2
        }
    }
}

fn run_command(args: Vec<OsString>) -> Result<u8, String> {
    let print_only = match args.as_slice() {
        [] => false,
        [arg] if arg == "--print" => true,
        [arg] if arg == "--help" || arg == "-h" => {
            println!("{USAGE}");
            return Ok(0);
        }
        _ => return Err(USAGE.to_owned()),
    };
    let runtime = env::var_os("XDG_RUNTIME_DIR")
        .filter(|path| !path.is_empty())
        .ok_or("the session runtime directory is unavailable")?;
    let config = Path::new(&runtime).join("scottland/wayfire.ini");
    let text =
        fs::read_to_string(&config).map_err(|error| format!("{}: {error}", config.display()))?;
    let rows = read_bindings(&text)?;
    let labels: String = rows
        .iter()
        .map(|row| format!("{}\n", row.display))
        .collect();
    if print_only {
        print!("{labels}");
        return Ok(0);
    }
    let picker = executable("scottland-list-picker")?;
    let socket = env::var_os("WAYFIRE_SOCKET")
        .filter(|value| !value.is_empty())
        .ok_or("the Scottland compositor session is unavailable")?;
    let target = focused_window(Path::new(&socket))?;
    let mut child = Command::new(picker)
        .args(["--prompt", "Search session shortcuts"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| error.to_string())?;
    let mut input = child.stdin.take().expect("piped input");
    let selected = std::thread::scope(|scope| {
        let writer = scope.spawn(|| {
            let result = input.write_all(labels.as_bytes());
            drop(input);
            result
        });
        let output = child.wait_with_output()?;
        let written = writer
            .join()
            .expect("shortcut writer only writes to a pipe");
        if output.status.success() {
            written?;
        }
        Ok::<_, std::io::Error>(output)
    })
    .map_err(|error| error.to_string())?;
    if !selected.status.success() {
        std::io::stderr()
            .write_all(&selected.stderr)
            .map_err(|error| error.to_string())?;
        return Ok(selected
            .status
            .code()
            .and_then(|code| u8::try_from(code).ok())
            .unwrap_or(2));
    }
    let display = std::str::from_utf8(&selected.stdout).map_err(|error| error.to_string())?;
    let row = rows
        .iter()
        .find(|row| row.display == display.trim_end_matches('\n'))
        .ok_or("the picker returned an unknown shortcut")?;
    if !row.chords.iter().any(|chord| keyboard_chord(chord)) {
        return Ok(0);
    }
    if !row.command.is_empty() {
        Command::new("/bin/sh")
            .args(["-c", &row.command])
            .spawn()
            .map_err(|error| error.to_string())?;
        return Ok(0);
    }
    let target = if needs_target(row) {
        Some(target.ok_or(
            "this shortcut needs a target window, but none was focused when the list opened",
        )?)
    } else {
        None
    };
    for chord in &row.chords {
        if let Some(data) = binding_request(chord, target) {
            let response = ipc(Path::new(&socket), "scottland/run-binding", data)?;
            if response["result"] != "not-runnable" {
                return Ok(0);
            }
        }
    }
    Ok(0)
}

fn executable(name: &str) -> Result<PathBuf, String> {
    use std::os::unix::fs::PermissionsExt;
    env::var_os("PATH")
        .iter()
        .flat_map(env::split_paths)
        .map(|dir| dir.join(name))
        .find(|candidate| {
            fs::metadata(candidate).is_ok_and(|metadata| {
                metadata.is_file() && metadata.permissions().mode() & 0o111 != 0
            })
        })
        .or_else(|| {
            let path = scottland::dirs::hooks_dir().join("libexec").join(name);
            path.is_file().then_some(path)
        })
        .ok_or_else(|| format!("{name} is not installed"))
}

fn parse_options(text: &str) -> Result<Vec<((String, String), String)>, String> {
    let mut section = "";
    let mut pending: Option<((String, String), String)> = None;
    let mut options: Vec<((String, String), String)> = Vec::new();
    let mut positions = HashMap::new();
    for line in text.lines().map(str::trim) {
        if line.is_empty() || line.starts_with(['#', ';']) {
            continue;
        }
        let (piece, continued) = line
            .strip_suffix('\\')
            .map_or((line, false), |line| (line.trim_end(), true));
        let entry = if let Some((key, mut value)) = pending.take() {
            value.push(' ');
            value.push_str(piece);
            (key, value)
        } else if let Some(section_name) = line
            .strip_prefix('[')
            .and_then(|line| line.strip_suffix(']'))
        {
            section = section_name.trim();
            if section.is_empty() {
                return Err("the session configuration has an empty section name".into());
            }
            continue;
        } else {
            let (name, value) = piece
                .split_once('=')
                .ok_or("the session configuration contains a malformed line")?;
            if section.is_empty() {
                return Err("the session configuration has an option outside a section".into());
            }
            let name = name.trim();
            if name.is_empty() {
                return Err("the session configuration contains an unnamed option".into());
            }
            (
                (section.to_owned(), name.to_owned()),
                value.trim().to_owned(),
            )
        };
        if continued {
            pending = Some(entry);
        } else if let Some(&index) = positions.get(&entry.0) {
            options[index] = entry;
        } else {
            positions.insert(entry.0.clone(), options.len());
            options.push(entry);
        }
    }
    if pending.is_some() {
        return Err("the session configuration ends in an incomplete continuation".into());
    }
    Ok(options)
}

fn read_bindings(text: &str) -> Result<Vec<Binding>, String> {
    let options = parse_options(text)?;
    let values: HashMap<_, _> = options
        .iter()
        .map(|((section, name), value)| ((section.as_str(), name.as_str()), value.trim()))
        .collect();
    let mut rows = Vec::new();
    let mut totals = HashMap::new();
    for ((section, option), value) in &options {
        let find_prefix = || {
            BINDING_PREFIXES
                .iter()
                .find_map(|prefix| option.strip_prefix(prefix))
        };
        let binding_option = match section.as_str() {
            "command" => find_prefix().is_some(),
            _ => find_prefix().is_some() || option != "modifier",
        };
        let tokens = value.split_whitespace();
        let has_key = value.contains("KEY_") || value.contains("BTN_");
        if !binding_option
            || value.is_empty()
            || !(has_key || tokens.clone().all(|token| modifier(token).is_some()))
        {
            continue;
        }
        let command_name = if section == "command" {
            find_prefix().map(|suffix| format!("command_{suffix}"))
        } else if section == "scottland" {
            option
                .strip_prefix("shortcut_keys_")
                .map(|suffix| format!("shortcut_command_{suffix}"))
        } else {
            None
        };
        let label_command = command_name
            .as_deref()
            .and_then(|name| values.get(&(section.as_str(), name)))
            .copied()
            .unwrap_or("");
        let label = DEFAULT_LABELS
            .iter()
            .find(|((sec, opt), _)| *sec == section && *opt == option)
            .map(|(_, label)| (*label).to_owned())
            .unwrap_or_else(|| {
                if label_command.is_empty() {
                    capitalize(&find_prefix().unwrap_or(option).replace('_', " "))
                } else {
                    label_command.to_owned()
                }
            });
        let chords: Vec<_> = value
            .split('|')
            .map(str::trim)
            .filter(|part| !part.is_empty())
            .map(str::to_owned)
            .collect();
        let display = format!(
            "{} → {label}",
            chords
                .iter()
                .map(|chord| pretty_chord(chord))
                .collect::<Vec<_>>()
                .join(" / ")
        );
        *totals.entry(display.clone()).or_insert(0) += 1;
        rows.push(Binding {
            section: section.clone(),
            option: option.clone(),
            command: if section == "command" {
                label_command.to_owned()
            } else {
                String::new()
            },
            chords,
            display,
        });
    }
    let mut ordinals = HashMap::new();
    for row in &mut rows {
        if totals[&row.display] > 1 {
            let index = ordinals.entry(row.display.clone()).or_insert(0);
            *index += 1;
            row.display.push_str(&format!(" · {index}"));
        }
    }
    Ok(rows)
}

fn capitalize(text: &str) -> String {
    let mut characters = text.chars();
    characters
        .next()
        .map(|initial| initial.to_uppercase().chain(characters).collect())
        .unwrap_or_default()
}

fn modifier(token: &str) -> Option<&'static str> {
    match token.to_ascii_lowercase().as_str() {
        "<super>" => Some("Super"),
        "<ctrl>" => Some("Ctrl"),
        "<alt>" => Some("Alt"),
        "<shift>" => Some("Shift"),
        _ => None,
    }
}

fn label_for<'a>(labels: &'a [(&str, &str)], token: &str) -> Option<&'a str> {
    labels
        .iter()
        .find(|(name, _)| *name == token)
        .map(|(_, label)| *label)
}

fn pretty_chord(chord: &str) -> String {
    let mut pieces: Vec<_> = chord
        .split_whitespace()
        .filter_map(modifier)
        .map(str::to_owned)
        .collect();
    let mut keys = chord
        .split_whitespace()
        .filter(|token| {
            let upper = token.to_ascii_uppercase();
            upper.starts_with("KEY_") || upper.starts_with("BTN_")
        })
        .map(|token| {
            label_for(PRETTY_OVERRIDES, token)
                .or_else(|| label_for(KEY_NAMES, token))
                .or_else(|| label_for(BUTTONS, token))
                .map(str::to_owned)
                .unwrap_or_else(|| {
                    if let Some(number) = token
                        .strip_prefix("KEY_KP")
                        .filter(|n| n.len() == 1 && n.as_bytes()[0].is_ascii_digit())
                    {
                        format!("Keypad {number}")
                    } else {
                        token
                            .strip_prefix("KEY_")
                            .unwrap_or(token)
                            .replace('_', " ")
                    }
                })
        })
        .peekable();
    if keys.peek().is_none() {
        pieces.push("hold".to_owned());
    }
    pieces.extend(keys);
    pieces.join(" + ")
}

fn keyboard_chord(chord: &str) -> bool {
    let tokens = chord.split_whitespace().map(str::to_ascii_uppercase);
    tokens.clone().any(|token| token.starts_with("KEY_"))
        && !tokens.clone().any(|token| token.starts_with("BTN_"))
}

fn needs_target(row: &Binding) -> bool {
    matches!(
        row.section.as_str(),
        "core" | "grid" | "vswitch" | "fast-switcher" | "wrot" | "wm-actions"
    ) || (row.section == "scottland" && row.option == "move")
        || (row.section == "oswitch" && row.option == "next_output_with_win")
}

fn binding_request(chord: &str, target: Option<u64>) -> Option<Value> {
    let mut modifiers = Vec::new();
    let mut key = None;
    for token in chord.split_whitespace() {
        if let Some(name) = modifier(token) {
            modifiers.push(name.to_ascii_uppercase());
        } else {
            let token = token.to_ascii_uppercase();
            let code = token.strip_prefix("KEY_")?;
            key = Some(
                label_for(KEY_NAMES, &token)
                    .map(str::to_owned)
                    .unwrap_or_else(|| {
                        if let Some(number) = code
                            .strip_prefix("KP")
                            .filter(|n| n.len() == 1 && n.as_bytes()[0].is_ascii_digit())
                        {
                            format!("KP_{number}")
                        } else {
                            code.split('_')
                                .map(|part| capitalize(&part.to_ascii_lowercase()))
                                .collect::<Vec<_>>()
                                .join("_")
                        }
                    }),
            );
        }
    }
    let mut data = json!({"key": key?, "mods": modifiers.join(" ")});
    if let Some(target) = target {
        data["target"] = json!(target);
    }
    Some(data)
}

fn focused_window(socket: &Path) -> Result<Option<u64>, String> {
    let response = ipc(
        socket,
        "scottland/desktop-model",
        json!({"slice": "desktop"}),
    )?;
    let mut focused = response["windows"]
        .as_array()
        .into_iter()
        .flatten()
        .filter(|window| window["focused"] == true)
        .filter_map(|window| window["id"].as_u64());
    let first = focused.next();
    Ok(if focused.next().is_none() {
        first
    } else {
        None
    })
}

fn ipc(socket: &Path, method: &str, data: Value) -> Result<Value, String> {
    let mut stream = UnixStream::connect(socket).map_err(|error| error.to_string())?;
    let timeout = Some(Duration::from_secs(3));
    stream
        .set_read_timeout(timeout)
        .and_then(|_| stream.set_write_timeout(timeout))
        .map_err(|error| error.to_string())?;
    let request = serde_json::to_vec(&json!({"method": method, "data": data}))
        .map_err(|error| error.to_string())?;
    let mut length = [0; 4];
    stream
        .write_all(&(request.len() as u32).to_le_bytes())
        .and_then(|_| stream.write_all(&request))
        .and_then(|_| stream.read_exact(&mut length))
        .map_err(|error| error.to_string())?;
    let length = u32::from_le_bytes(length) as usize;
    if length > 16 * 1024 * 1024 {
        return Err("compositor reply exceeds the protocol limit".into());
    }
    let mut reply = vec![0; length];
    stream
        .read_exact(&mut reply)
        .map_err(|error| error.to_string())?;
    let response: Value = serde_json::from_slice(&reply).map_err(|error| error.to_string())?;
    if let Some(error) = response["error"].as_str().filter(|error| !error.is_empty()) {
        return Err(error.to_owned());
    }
    Ok(response)
}
