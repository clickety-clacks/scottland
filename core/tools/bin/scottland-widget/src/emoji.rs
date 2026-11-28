use std::env;
use std::ffi::OsString;
use std::fs;
use std::io::{self, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

const USAGE: &str = "usage: scottland-emoji [--copy]";

pub fn run(args: impl Iterator<Item = OsString>) -> u8 {
    match choose(args) {
        Ok(status) => status,
        Err(error) => {
            eprintln!("scottland-emoji: {error}");
            2
        }
    }
}

fn choose(args: impl Iterator<Item = OsString>) -> Result<u8, String> {
    let mut copy = false;
    for arg in args {
        match arg.to_str() {
            Some("--copy") => copy = true,
            Some("--help" | "-h") => {
                println!("{USAGE}");
                return Ok(0);
            }
            _ => return Err(USAGE.to_owned()),
        }
    }

    let hooks = scottland::dirs::hooks_dir();
    let data_path = hooks.join("emoji/emoji.tsv");
    let data = if data_path.is_file() {
        fs::read_to_string(data_path)
    } else {
        fs::read_to_string("/usr/share/scottland/emoji/emoji.tsv")
    }
    .map_err(|error| format!("could not read the Unicode emoji catalogue: {error}"))?;
    let entries = entries(&data)?;
    let picker = helper(&hooks, "scottland-list-picker")?;
    let clipboard = helper(&hooks, "scottland-clipboard")?;
    let target = if copy {
        None
    } else {
        Some(clipboard_token(
            &clipboard,
            "focused-target",
            "there is no focused app window",
        )?)
    };
    let mut snapshot = if copy {
        None
    } else {
        let id = clipboard_token(
            &clipboard,
            "snapshot",
            "could not preserve the current clipboard",
        )?;
        Some(Snapshot {
            clipboard: &clipboard,
            id,
        })
    };

    let labels: String = entries
        .iter()
        .map(|(_, label)| format!("{label}\n"))
        .collect();
    let selected = with_input(
        Command::new(picker).args(["--prompt", "Choose an emoji"]),
        labels.as_bytes(),
    )?;
    if !selected.status.success() {
        return report_failure(selected, None);
    }
    let selected = std::str::from_utf8(&selected.stdout).map_err(|error| error.to_string())?;
    let emoji = entries
        .iter()
        .find(|(_, label)| *label == selected.trim_end_matches('\n'))
        .map(|(emoji, _)| *emoji)
        .ok_or("the picker returned an unknown emoji")?;
    let mut action = Command::new(&clipboard);
    match (&snapshot, &target) {
        (Some(snapshot), Some(target)) => {
            action.args(["type-text", "--snapshot", &snapshot.id, "--target", target]);
        }
        _ => {
            action.args(["copy-text", "--copy-only"]);
        }
    }
    let delivered = with_input(&mut action, emoji.as_bytes())?;
    if !delivered.status.success() {
        return report_failure(delivered, Some("could not deliver the selected emoji"));
    }
    // type-text consumes the snapshot when it succeeds. Drop otherwise releases it.
    if let Some(snapshot) = snapshot.as_mut() {
        snapshot.id.clear();
    }
    Ok(0)
}

fn entries(data: &str) -> Result<Vec<(&str, String)>, String> {
    let mut rows = Vec::new();
    for (index, line) in data.lines().enumerate() {
        if line.is_empty() || line.starts_with("# ") {
            continue;
        }
        let (emoji, name) = line
            .split_once('\t')
            .filter(|(emoji, name)| !emoji.is_empty() && !name.is_empty())
            .ok_or_else(|| format!("invalid emoji data row {}", index + 1))?;
        rows.push((emoji, format!("{emoji} {name}")));
    }
    if rows.is_empty() {
        return Err("the Unicode emoji data is empty".to_owned());
    }
    Ok(rows)
}

fn helper(hooks: &Path, name: &str) -> Result<PathBuf, String> {
    env::var_os("PATH")
        .iter()
        .flat_map(env::split_paths)
        .map(|path| path.join(name))
        .find(|path| {
            fs::metadata(path).is_ok_and(|metadata| {
                metadata.is_file() && metadata.permissions().mode() & 0o111 != 0
            })
        })
        .or_else(|| {
            let path = hooks.join("libexec").join(name);
            path.is_file().then_some(path)
        })
        .ok_or_else(|| format!("{name} is not installed"))
}

fn clipboard_token(clipboard: &Path, command: &str, fallback: &str) -> Result<String, String> {
    let output = Command::new(clipboard)
        .arg(command)
        .output()
        .map_err(|error| error.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr)
            .lines()
            .next()
            .unwrap_or(fallback)
            .to_owned());
    }
    let token = std::str::from_utf8(&output.stdout)
        .map_err(|error| error.to_string())?
        .trim();
    if token.is_empty() || !token.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err(format!("{command} returned an invalid identifier"));
    }
    Ok(token.to_owned())
}

struct Snapshot<'a> {
    clipboard: &'a Path,
    id: String,
}

impl Drop for Snapshot<'_> {
    fn drop(&mut self) {
        if !self.id.is_empty() {
            let _ = Command::new(self.clipboard)
                .args(["release", &self.id])
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status();
        }
    }
}

fn with_input(command: &mut Command, input: &[u8]) -> Result<Output, String> {
    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| error.to_string())?;
    let mut stdin = child.stdin.take().expect("piped input");
    let output = std::thread::scope(|scope| {
        let writer = scope.spawn(move || stdin.write_all(input));
        let output = child.wait_with_output();
        let written = writer.join().expect("input writer only writes to a pipe");
        match (output, written) {
            (Ok(output), _) if !output.status.success() => Ok(output),
            (Ok(output), Ok(())) => Ok(output),
            (Err(error), _) | (_, Err(error)) => Err(error),
        }
    });
    output.map_err(|error| error.to_string())
}

fn report_failure(output: Output, fallback: Option<&str>) -> Result<u8, String> {
    if !output.stderr.is_empty() {
        io::stderr()
            .write_all(&output.stderr)
            .map_err(|error| error.to_string())?;
    } else if let Some(fallback) = fallback {
        eprintln!("scottland-emoji: {fallback}");
    }
    Ok(output
        .status
        .code()
        .and_then(|code| u8::try_from(code).ok())
        .unwrap_or(2))
}
