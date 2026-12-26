mod clipboard;
mod clipboard_labels;
mod clipboard_protocol;
mod emoji;
mod helpers;
mod keybinding_labels;
mod keybindings;
mod list_picker;

use std::env;
use std::io::{self, Write};
use std::process::ExitCode;

use scottland_widget::{SystemBackend, run};

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1).peekable();
    match args.peek().and_then(|arg| arg.to_str()) {
        Some("emoji") => return ExitCode::from(emoji::run(args.skip(1))),
        Some("keybindings") => return ExitCode::from(keybindings::run(args.skip(1))),
        Some("select-list") => return ExitCode::from(list_picker::run(args.skip(1))),
        Some("clipboard") => return ExitCode::from(clipboard::run(args.skip(1))),
        _ => {}
    }
    let output = run(args, &mut SystemBackend::default());
    if let Err(error) = io::stdout().write_all(&output.stdout) {
        eprintln!("scottland-widget: could not write output: {error}");
        return ExitCode::FAILURE;
    }
    if let Err(error) = io::stderr().write_all(&output.stderr) {
        eprintln!("scottland-widget: could not write error: {error}");
        return ExitCode::FAILURE;
    }
    ExitCode::from(output.status)
}
