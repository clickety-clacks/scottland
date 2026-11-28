mod emoji;

use std::env;
use std::io::{self, Write};
use std::process::ExitCode;

use scottland_widget::{SystemBackend, run};

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1).peekable();
    if args.next_if(|arg| arg == "emoji").is_some() {
        return ExitCode::from(emoji::run(args));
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
