use crate::desktop::{Desktop, session_command};
use crate::overlay::PrivateDir;
use crate::record::process_start;
use crate::run::with_input;
use scottland::capture::Rect;
use scottland::session::Session;
use serde_json::json;
use std::fs;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Stdio};
use std::thread;
use std::time::{Duration, Instant};

const QML: &str = include_str!("webcam.qml");
const MARGIN: u64 = 40;
const MIN_HEIGHT: u64 = 90;

#[derive(Debug, PartialEq)]
pub enum Resize {
    Smaller,
    Larger,
    Reset,
}

pub struct Overlay {
    child: Option<Child>,
    directory: Option<PrivateDir>,
}

impl Overlay {
    pub fn open(session: &Session, desktop: &Desktop, rect: Rect) -> Result<Option<Self>, String> {
        let Some(geometry) = placement(desktop, rect) else {
            eprintln!(
                "webcam: the recorded area is too small for the overlay; recording the screen only"
            );
            return Ok(None);
        };
        match Self::launch(session, geometry) {
            Ok(value) => Ok(value),
            Err(OpenError::Cancelled) => {
                Err("webcam choice cancelled; recording did not start".into())
            }
            Err(OpenError::Unavailable(reason)) => {
                eprintln!("webcam: {reason}; recording the screen only");
                Ok(None)
            }
        }
    }

    fn launch(session: &Session, mut config: serde_json::Value) -> Result<Option<Self>, OpenError> {
        let directory =
            PrivateDir::create_named("capture-webcam").map_err(OpenError::Unavailable)?;
        let path = directory.path();
        let launcher = std::process::id() as i32;
        let started = process_start(launcher)
            .ok_or_else(|| OpenError::Unavailable("cannot identify the capture launcher".into()))?;
        config["launcher"] = json!({ "pid": launcher, "started": started.to_string() });
        for (name, content) in [("shell.qml", QML), ("step", "1")] {
            fs::write(path.join(name), content)
                .map_err(|error| OpenError::Unavailable(error.to_string()))?;
        }
        let mut command = session_command(session, "qs");
        command
            .args(["-n", "-p"])
            .arg(path.join("shell.qml"))
            .env("SCOTTLAND_CAPTURE_WEBCAM", config.to_string())
            .env("SCOTTLAND_CAPTURE_WEBCAM_DIR", path)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        // Like the recorder, the overlay can outlive the initiating key binding or shell.
        // Its watchdog exits when the launcher or, after handoff, the recorder disappears.
        unsafe {
            command.pre_exec(|| {
                if libc::setsid() == -1 {
                    return Err(std::io::Error::last_os_error());
                }
                Ok(())
            });
        }
        let child = command.spawn().map_err(|error| {
            OpenError::Unavailable(format!("could not launch the camera overlay: {error}"))
        })?;
        let mut overlay = Self {
            child: Some(child),
            directory: Some(directory),
        };
        let (pid, started) = overlay
            .child
            .as_ref()
            .and_then(|child| {
                let pid = child.id() as i32;
                Some((pid, process_start(pid)?))
            })
            .ok_or_else(|| OpenError::Unavailable("camera overlay exited".into()))?;
        overlay.write("process", &format!("{pid} {started}"))?;
        let data = overlay.wait_for("cameras")?;
        let cameras: Vec<String> = serde_json::from_str(&data)
            .map_err(|error| OpenError::Unavailable(format!("camera list is invalid: {error}")))?;
        let choice = match cameras.as_slice() {
            [] => return Err(OpenError::Unavailable("no camera was found".into())),
            [_] => 0,
            _ => pick_camera(session, &cameras)?,
        };
        overlay.write("choice", &choice.to_string())?;
        overlay.wait_for("ready")?;
        Ok(Some(overlay))
    }

    fn path(&self) -> &Path {
        self.directory
            .as_ref()
            .expect("running webcam directory")
            .path()
    }

    fn write(&self, name: &str, content: &str) -> Result<(), OpenError> {
        fs::write(self.path().join(name), content)
            .map_err(|error| OpenError::Unavailable(error.to_string()))
    }

    fn wait_for(&mut self, name: &str) -> Result<String, OpenError> {
        let deadline = Instant::now() + Duration::from_secs(5);
        loop {
            if let Ok(data) = fs::read_to_string(self.path().join(name)) {
                return Ok(data);
            }
            if self
                .child
                .as_mut()
                .expect("running webcam child")
                .try_wait()
                .ok()
                .flatten()
                .is_some()
                || Instant::now() >= deadline
            {
                return Err(OpenError::Unavailable(if name == "ready" {
                    "the camera could not be opened".into()
                } else {
                    "the camera overlay could not list video devices".into()
                }));
            }
            thread::sleep(Duration::from_millis(25));
        }
    }

    /// Attach the overlay lifetime to the recorder before the start command exits.
    pub fn attach(&mut self, pid: i32, started: u64) -> Result<(), String> {
        self.write("recording", &format!("{pid} {started}"))
            .and_then(|()| self.wait_for("attached").map(|_| ()))
            .map_err(|_| "cannot attach webcam to the recording".into())
    }

    pub fn handoff(mut self) {
        self.child.take();
        self.directory
            .take()
            .expect("running webcam directory")
            .keep();
    }
}

impl Drop for Overlay {
    fn drop(&mut self) {
        if let Some(child) = &mut self.child {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

enum OpenError {
    Unavailable(String),
    Cancelled,
}

fn pick_camera(session: &Session, names: &[String]) -> Result<usize, OpenError> {
    let choices: Vec<_> = names
        .iter()
        .enumerate()
        .map(|(index, name)| format!("{}. {}", index + 1, name.replace(['\r', '\n'], " ")))
        .collect();
    let output = with_input(
        session_command(session, "scottland-list-picker").args(["--prompt", "Choose a camera"]),
        choices.join("\n").as_bytes(),
    )
    .map_err(|error| OpenError::Unavailable(format!("cannot open the camera picker: {error}")))?;
    if output.status.code() == Some(1) {
        return Err(OpenError::Cancelled);
    }
    if !output.status.success() {
        return Err(OpenError::Unavailable("the camera picker failed".into()));
    }
    let selected = String::from_utf8_lossy(&output.stdout);
    choices
        .iter()
        .position(|choice| choice == selected.trim_end_matches('\n'))
        .ok_or_else(|| {
            OpenError::Unavailable("the camera picker returned an unknown device".into())
        })
}

fn height_steps(width: u64, height: u64) -> Option<[u64; 3]> {
    let fitting = height
        .saturating_sub(2 * MARGIN)
        .min(width.saturating_sub(2 * MARGIN) * 9 / 8);
    if fitting < MIN_HEIGHT {
        return None;
    }
    Some(
        [height * 9 / 50, height / 4, height * 27 / 80]
            .map(|step| step.max(MIN_HEIGHT).min(fitting)),
    )
}

fn placement(desktop: &Desktop, rect: Rect) -> Option<serde_json::Value> {
    let right = rect.x + i64::try_from(rect.width).ok()? - MARGIN as i64;
    let bottom = rect.y + i64::try_from(rect.height).ok()? - MARGIN as i64;
    for output in &desktop.outputs {
        let edge_right = output.rect.x + output.rect.width as i64;
        let edge_bottom = output.rect.y + output.rect.height as i64;
        if right > output.rect.x
            && right <= edge_right
            && bottom > output.rect.y
            && bottom <= edge_bottom
        {
            // A layer-shell surface belongs to one output, even when the region spans screens.
            let display_limit =
                ((right - output.rect.x) as u64 * 9 / 8).min((bottom - output.rect.y) as u64);
            if display_limit < MIN_HEIGHT {
                continue;
            }
            let steps =
                height_steps(rect.width, rect.height)?.map(|height| height.min(display_limit));
            return Some(json!({
                "output": output.name,
                "right": edge_right - right,
                "bottom": edge_bottom - bottom,
                "heights": steps,
            }));
        }
    }
    None
}

pub fn directory(owner: u32) -> Result<PathBuf, String> {
    Ok(crate::folders::private_parent()?.join(format!("capture-webcam-{owner}")))
}

fn running_process(path: &Path) -> Option<i32> {
    let identity = fs::read_to_string(path.join("process")).ok()?;
    let (pid, start) = identity.split_once(' ')?;
    let pid = pid.parse().ok()?;
    (process_start(pid)? == start.parse::<u64>().ok()?).then_some(pid)
}

pub fn clear(owner: u32) {
    if let Ok(path) = directory(owner) {
        if let Some(pid) = running_process(&path) {
            // SAFETY: this private state records the QML child and its process start time.
            unsafe {
                libc::kill(pid, libc::SIGTERM);
            }
        }
        let _ = fs::remove_dir_all(path);
    }
}

pub fn resize(owner: u32, action: &Resize) -> Result<(), String> {
    let path = directory(owner)?;
    if running_process(&path).is_none() {
        return Err("the recording has no active webcam overlay".into());
    }
    let step_path = path.join("step");
    let step = fs::read_to_string(&step_path)
        .ok()
        .and_then(|text| text.parse::<u8>().ok())
        .filter(|step| *step <= 2)
        .unwrap_or(1);
    let next = match action {
        Resize::Smaller => step.saturating_sub(1),
        Resize::Larger => (step + 1).min(2),
        Resize::Reset => 1,
    };
    let temporary = path.join(format!("step-{}", std::process::id()));
    fs::write(&temporary, next.to_string())
        .and_then(|_| fs::rename(&temporary, &step_path))
        .map_err(|error| format!("cannot resize the webcam overlay: {error}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fits_the_recorded_area() {
        assert_eq!(height_steps(1920, 1080), Some([194, 270, 364]));
        assert_eq!(height_steps(200, 1000), Some([135; 3]));
        assert_eq!(height_steps(30, 30), None);
        assert_eq!(height_steps(160, 170), Some([90; 3]));
    }
}
