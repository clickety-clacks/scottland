use std::env;
use std::fs;
use std::io::Write;
use std::os::unix::fs::PermissionsExt;
use std::path::PathBuf;
use std::process::{Command, Output, Stdio};

pub fn on_path(name: &str) -> Option<PathBuf> {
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

pub fn helper(name: &str) -> Result<PathBuf, String> {
    on_path(name)
        .or_else(|| {
            let path = scottland::dirs::hooks_dir().join("libexec").join(name);
            path.is_file().then_some(path)
        })
        .ok_or_else(|| format!("{name} is not installed"))
}

pub fn with_input(command: &mut Command, input: &[u8]) -> Result<Output, String> {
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
