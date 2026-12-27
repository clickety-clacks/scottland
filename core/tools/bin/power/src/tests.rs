use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::time::Duration;

use crate::battery::PowerSnapshot;
use crate::{
    Backend, Notice, ProfileMode, ProfileState, Urgency, WorkerFailure, execute,
    run_shutdown_worker,
};

#[derive(Default)]
struct FakeBackend {
    events: Vec<String>,
    snapshot: PowerSnapshot,
    profile: Option<ProfileState>,
    profile_state_error: Option<String>,
    set_profile_error: Option<String>,
    active_profile: Option<String>,
    remembered_ac: Option<String>,
    remembered_battery: Option<String>,
    remember_error: Option<String>,
    stay_awake: bool,
    stay_awake_error: Option<String>,
    schedule_error: Option<String>,
    display_error: Option<String>,
    close_error: Option<String>,
    executable: PathBuf,
    worker_error: Option<String>,
    inhibitor_error: Option<String>,
    surface_error: Option<String>,
    power_off_error: Option<WorkerFailure>,
    surface_finished: bool,
    notices: Vec<Notice>,
    hook_failures: Vec<String>,
}

impl Backend for FakeBackend {
    fn power_snapshot(&mut self) -> Result<PowerSnapshot, String> {
        self.events.push("power_snapshot".into());
        Ok(self.snapshot.clone())
    }

    fn profile_state(&mut self) -> Result<Option<ProfileState>, String> {
        self.events.push("profile_state".into());
        if let Some(error) = &self.profile_state_error {
            return Err(error.clone());
        }
        Ok(self.profile.clone())
    }

    fn set_active_profile(&mut self, profile: &str) -> Result<(), String> {
        self.events.push(format!("set_active_profile:{profile}"));
        if let Some(error) = &self.set_profile_error {
            return Err(error.clone());
        }
        if let Some(state) = self.profile.as_mut() {
            state.active = profile.to_string();
        }
        self.active_profile = Some(profile.to_string());
        Ok(())
    }

    fn remembered_profile(&mut self, mode: ProfileMode) -> Result<Option<String>, String> {
        self.events
            .push(format!("read_remembered:{}", mode.label()));
        Ok(match mode {
            ProfileMode::Ac => self.remembered_ac.clone(),
            ProfileMode::Battery => self.remembered_battery.clone(),
        })
    }

    fn remember_profile(&mut self, mode: ProfileMode, profile: &str) -> Result<(), String> {
        self.events
            .push(format!("remember:{}:{profile}", mode.label()));
        if let Some(error) = &self.remember_error {
            return Err(error.clone());
        }
        match mode {
            ProfileMode::Ac => self.remembered_ac = Some(profile.to_string()),
            ProfileMode::Battery => self.remembered_battery = Some(profile.to_string()),
        }
        Ok(())
    }

    fn stay_awake_record_exists(&mut self) -> Result<bool, String> {
        self.events.push("read_stay_awake".into());
        Ok(self.stay_awake)
    }

    fn set_stay_awake_record(&mut self, enabled: bool) -> Result<(), String> {
        self.events.push(format!("write_stay_awake:{enabled}"));
        if let Some(error) = &self.stay_awake_error {
            return Err(error.clone());
        }
        self.stay_awake = enabled;
        Ok(())
    }

    fn notify(&mut self, notice: &Notice) -> Result<(), String> {
        self.events.push("notify".into());
        self.notices.push(notice.clone());
        Ok(())
    }

    fn run_battery_hooks(&mut self, percentage: u8) -> Vec<String> {
        self.events.push(format!("battery_hooks:{percentage}"));
        self.hook_failures.clone()
    }

    fn schedule_logout(&mut self) -> Result<(), String> {
        self.events.push("schedule_logout".into());
        self.schedule_error.clone().map_or(Ok(()), Err)
    }

    fn schedule_reboot(&mut self) -> Result<(), String> {
        self.events.push("schedule_reboot".into());
        self.schedule_error.clone().map_or(Ok(()), Err)
    }

    fn show_osd(&mut self, message: &str, icon: &str, duration_ms: u32) -> Result<(), String> {
        self.events
            .push(format!("show_osd:{message}:{icon}:{duration_ms}"));
        self.display_error.clone().map_or(Ok(()), Err)
    }

    fn close_all(&mut self) -> Result<(), String> {
        self.events.push("close_all".into());
        self.close_error.clone().map_or(Ok(()), Err)
    }

    fn sleep(&mut self, duration: Duration) {
        self.events.push(format!("sleep:{}", duration.as_secs()));
    }

    fn current_executable(&mut self) -> Result<PathBuf, String> {
        self.events.push("current_executable".into());
        Ok(self.executable.clone())
    }

    fn start_shutdown_worker(&mut self, executable: &Path) -> Result<(), String> {
        self.events
            .push(format!("start_worker:{}", executable.display()));
        self.worker_error.clone().map_or(Ok(()), Err)
    }

    fn acquire_shutdown_inhibitor(&mut self) -> Result<(), String> {
        self.events.push("acquire_inhibitor".into());
        self.inhibitor_error.clone().map_or(Ok(()), Err)
    }

    fn spawn_shutdown_surface(&mut self) -> Result<(), String> {
        self.events.push("spawn_surface".into());
        self.surface_error.clone().map_or(Ok(()), Err)
    }

    fn power_off(&mut self) -> Result<(), WorkerFailure> {
        if self.surface_finished {
            self.events.push("power_off_after_surface".into());
        } else {
            self.events.push("power_off_surface_pending".into());
        }
        self.power_off_error.clone().map_or(Ok(()), Err)
    }

    fn release_shutdown_inhibitor(&mut self) {
        self.events.push("release_inhibitor".into());
    }
}

fn args(words: &[&str]) -> Vec<OsString> {
    words.iter().map(OsString::from).collect()
}

fn event_names(backend: &FakeBackend) -> Vec<&str> {
    backend.events.iter().map(String::as_str).collect()
}

#[test]
fn refused_logout_schedule_leaves_windows_and_display_untouched() {
    let mut backend = FakeBackend {
        schedule_error: Some("timer refused".into()),
        ..FakeBackend::default()
    };

    let output = execute(&args(&["logout"]), &mut backend);

    assert_eq!(output.status, 1);
    assert!(output.stdout.is_empty());
    assert!(output.stderr.contains("timer refused"));
    assert_eq!(event_names(&backend), vec!["schedule_logout"]);
}

#[test]
fn inhibitor_refusal_never_starts_display_or_closes_windows() {
    let mut backend = FakeBackend {
        inhibitor_error: Some("inhibitor refused".into()),
        ..FakeBackend::default()
    };

    let status = run_shutdown_worker(&mut backend);

    assert_eq!(status, 1);
    assert_eq!(event_names(&backend), vec!["acquire_inhibitor", "notify"]);
    assert_eq!(backend.notices.len(), 1);
    assert_eq!(backend.notices[0].summary, "Shutdown failed");
    assert_eq!(backend.notices[0].urgency, Urgency::Critical);
}
