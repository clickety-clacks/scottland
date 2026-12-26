mod portal;
mod session_osd;

use std::ffi::OsString;

pub use portal::{FileChooserRequest, FileChooserResult, SystemFileChooser};
pub use session_osd::{OsdRequest, SystemOsdPresenter, focused_output_for, request_wayfire};

const USAGE: &str = "usage: scottland-widget <file-select [--title TITLE] [--multiple] [--directory] [--extensions \"EXT EXT...\"]|emoji [--copy]|keybindings [--print]|select-list [--show-empty] [--prompt TEXT]|clipboard COMMAND|osd --message TEXT [--icon NAME] [--progress N] [--duration MS]>";

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CommandOutput {
    pub status: u8,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

impl CommandOutput {
    fn success(stdout: Vec<u8>) -> Self {
        Self {
            status: 0,
            stdout,
            stderr: Vec::new(),
        }
    }

    fn failure(status: u8, message: impl AsRef<str>) -> Self {
        let mut stderr = format!("scottland-widget: {}\n", message.as_ref()).into_bytes();
        if status == 2 && message.as_ref() == USAGE {
            stderr.clear();
            stderr.extend_from_slice(format!("{USAGE}\n").as_bytes());
        }
        Self {
            status,
            stdout: Vec::new(),
            stderr,
        }
    }
}

pub trait FileChooser {
    fn choose(&mut self, request: &FileChooserRequest) -> Result<FileChooserResult, String>;
}

pub trait OsdPresenter {
    fn present(&mut self, request: &OsdRequest) -> Result<(), String>;
}

#[derive(Default)]
pub struct SystemBackend {
    pub file_chooser: SystemFileChooser,
    pub osd_presenter: SystemOsdPresenter,
}

impl FileChooser for SystemBackend {
    fn choose(&mut self, request: &FileChooserRequest) -> Result<FileChooserResult, String> {
        self.file_chooser.choose(request)
    }
}

impl OsdPresenter for SystemBackend {
    fn present(&mut self, request: &OsdRequest) -> Result<(), String> {
        self.osd_presenter.present(request)
    }
}

pub fn run(
    args: impl IntoIterator<Item = OsString>,
    backend: &mut (impl FileChooser + OsdPresenter),
) -> CommandOutput {
    let args = match args
        .into_iter()
        .map(|arg| {
            arg.into_string()
                .map_err(|_| "arguments must be valid UTF-8".to_string())
        })
        .collect::<Result<Vec<_>, _>>()
    {
        Ok(args) => args,
        Err(error) => return CommandOutput::failure(2, error),
    };

    match args.first().map(String::as_str) {
        Some("file-select") => run_file_select(&args[1..], backend),
        Some("osd") => run_osd(&args[1..], backend),
        Some("__focused-output") if args.len() == 1 => match session_osd::focused_output_name() {
            Ok(name) => CommandOutput::success(format!("{name}\n").into_bytes()),
            Err(error) => CommandOutput::failure(1, error),
        },
        Some("--help" | "-h" | "help") if args.len() == 1 => {
            CommandOutput::success(format!("{USAGE}\n").into_bytes())
        }
        Some("--version" | "-V") if args.len() == 1 => CommandOutput::success(
            format!("scottland-widget {}\n", env!("CARGO_PKG_VERSION")).into_bytes(),
        ),
        _ => CommandOutput::failure(2, USAGE),
    }
}

fn run_file_select(
    args: &[String],
    backend: &mut (impl FileChooser + OsdPresenter),
) -> CommandOutput {
    let request = match FileChooserRequest::parse(args) {
        Ok(request) => request,
        Err(error) => return CommandOutput::failure(2, error),
    };
    match backend.choose(&request) {
        Ok(FileChooserResult::Cancelled) => CommandOutput {
            status: 1,
            stdout: Vec::new(),
            stderr: Vec::new(),
        },
        Ok(FileChooserResult::Selected(paths)) if paths.is_empty() => CommandOutput {
            status: 1,
            stdout: Vec::new(),
            stderr: Vec::new(),
        },
        Ok(FileChooserResult::Selected(paths)) => {
            let mut stdout = Vec::new();
            for path in paths {
                use std::os::unix::ffi::OsStrExt;
                stdout.extend_from_slice(path.as_os_str().as_bytes());
                stdout.push(b'\n');
            }
            CommandOutput::success(stdout)
        }
        Err(error) => CommandOutput::failure(2, error),
    }
}

fn run_osd(args: &[String], backend: &mut (impl FileChooser + OsdPresenter)) -> CommandOutput {
    let request = match OsdRequest::parse(args) {
        Ok(request) => request,
        Err(error) => return CommandOutput::failure(2, error),
    };
    match backend.present(&request) {
        Ok(()) => CommandOutput::success(Vec::new()),
        Err(error) => CommandOutput::failure(1, error),
    }
}
