mod media;

use serde_json::Value;
use std::collections::{BTreeSet, HashMap};
use std::env;
use std::ffi::OsStr;
use std::fs::{self, OpenOptions};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::os::fd::AsRawFd;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Output};
use std::time::{SystemTime, UNIX_EPOCH};

const USAGE: &str = "\
usage: scottland audio mic-mute
       scottland audio input set <source-name>
       scottland audio output set <sink-name>
       scottland audio output sink [sink-name]
       scottland audio output next
       scottland audio volume <raise|lower|mute-toggle|+N|-N>
       scottland audio brightness keyboard mute <on|off>
       scottland audio source <next|previous>
       scottland audio media <play-pause|next|previous>";

fn main() -> ExitCode {
    match dispatch(&env::args().skip(1).collect::<Vec<_>>()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("scottland-audio: {error}");
            ExitCode::from(1)
        }
    }
}

fn dispatch(args: &[String]) -> Result<(), String> {
    match args {
        [help] if help == "-h" || help == "--help" || help == "help" => {
            println!("{USAGE}");
            Ok(())
        }
        [mic_mute] if mic_mute == "mic-mute" => input_mute(),
        [input, set_default, source_name] if input == "input" && set_default == "set" => {
            input_set_default(source_name)
        }
        [output, set_default, sink_name] if output == "output" && set_default == "set" => {
            output_set_default(sink_name).map_err(|failure| failure.message)
        }
        [output, sink] if output == "output" && sink == "sink" => output_sink(None),
        [output, sink, sink_name] if output == "output" && sink == "sink" => {
            output_sink(Some(sink_name))
        }
        [output, next] if output == "output" && next == "next" => output_switch(),
        [volume, action] if volume == "volume" => output_volume(action),
        [output, volume, action] if output == "output" && volume == "volume" => {
            output_volume(action)
        }
        [brightness, keyboard, mute, action]
            if brightness == "brightness" && keyboard == "keyboard" && mute == "mute" =>
        {
            keyboard_mic_mute(action)
        }
        [command, action]
            if (command == "source" && matches!(action.as_str(), "next" | "previous"))
                || (command == "media"
                    && matches!(action.as_str(), "play-pause" | "next" | "previous")) =>
        {
            media::run(command, action)
        }
        [] => Err(USAGE.to_string()),
        _ => Err(USAGE.to_string()),
    }
}

fn run(program: &str, args: &[&str]) -> io::Result<Output> {
    Command::new(program).args(args).output()
}

fn stdout(output: io::Result<Output>) -> String {
    output
        .map(|output| String::from_utf8_lossy(&output.stdout).trim().to_string())
        .unwrap_or_default()
}

fn run_checked(program: &str, args: &[&str], action: &str) -> Result<Output, String> {
    let output = run(program, args).map_err(|error| format!("{action}: {error}"))?;
    if output.status.success() {
        return Ok(output);
    }
    let detail = String::from_utf8_lossy(&output.stderr).trim().to_string();
    if detail.is_empty() {
        Err(format!("{action} failed with {}", output.status))
    } else {
        Err(format!("{action} failed: {detail}"))
    }
}

fn checked_stdout(program: &str, args: &[&str], action: &str) -> Result<String, String> {
    let output = run_checked(program, args, action)?;
    Ok(String::from_utf8_lossy(&output.stdout).trim().to_string())
}

fn checked_default_sink_name() -> Result<String, String> {
    let name = checked_stdout("pactl", &["get-default-sink"], "read default audio output")?;
    if name.is_empty() {
        Err("no default audio output is set".into())
    } else {
        Ok(name)
    }
}

fn output_sink(sink_name: Option<&str>) -> Result<(), String> {
    let sink_name = match sink_name {
        Some(name) if !name.is_empty() => name.to_string(),
        Some(_) => return Err("could not resolve an empty audio sink name".into()),
        None => checked_default_sink_name()?,
    };
    let mut graph = AudioGraph::load();
    let resolved = graph.resolve(&sink_name);
    if resolved.is_empty() {
        return Err(format!("could not resolve audio sink {sink_name}"));
    }
    println!("{resolved}");
    Ok(())
}

fn input_mute() -> Result<(), String> {
    checked_default_source_name()?;
    run_checked(
        "wpctl",
        &["set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"],
        "toggle default input mute",
    )?;
    let status = checked_stdout(
        "wpctl",
        &["get-volume", "@DEFAULT_AUDIO_SOURCE@"],
        "read default input mute state",
    )?;
    let muted = status.contains("MUTED");
    let led = if muted { "on" } else { "off" };
    keyboard_mic_mute(led)?;
    let (icon, message) = microphone_osd(muted);
    show_osd(Some(icon), message, None);
    Ok(())
}

fn checked_default_source_name() -> Result<String, String> {
    let name = checked_stdout("pactl", &["get-default-source"], "read default audio input")?;
    if name.is_empty() {
        Err("no default audio input is set".into())
    } else {
        Ok(name)
    }
}

fn list_short_names(program: &str, args: &[&str], action: &str) -> Result<Vec<String>, String> {
    let output = checked_stdout(program, args, action)?;
    Ok(output
        .lines()
        .filter_map(|line| line.split_whitespace().nth(1).map(str::to_string))
        .collect())
}

fn move_streams<F>(
    stream_ids: Vec<String>,
    target: &str,
    mut move_stream: F,
) -> Result<(), Vec<String>>
where
    F: FnMut(&str, &str) -> Result<(), String>,
{
    let mut failures = Vec::new();
    for id in stream_ids {
        if let Err(error) = move_stream(&id, target) {
            failures.push(error);
        }
    }
    if failures.is_empty() {
        Ok(())
    } else {
        Err(failures)
    }
}

fn finish_input_stream_moves<F>(
    source_name: &str,
    stream_ids: Vec<String>,
    move_stream: F,
) -> Result<(), String>
where
    F: FnMut(&str, &str) -> Result<(), String>,
{
    move_streams(stream_ids, source_name, move_stream).map_err(|failures| {
        format!(
            "default input is {source_name}, but {}",
            failures.join("; ")
        )
    })
}

fn input_set_default(source_name: &str) -> Result<(), String> {
    if source_name.is_empty() {
        return Err("usage: scottland audio input set <source-name>".into());
    }
    let sources = list_short_names("pactl", &["list", "short", "sources"], "list audio inputs")?;
    if !sources.iter().any(|name| name == source_name) {
        return Err(format!("audio input {source_name} does not exist"));
    }
    run_checked(
        "pactl",
        &["set-default-source", source_name],
        "set default audio input",
    )?;
    let actual = checked_default_source_name()?;
    if actual != source_name {
        return Err(format!(
            "audio server selected input {actual} instead of {source_name}"
        ));
    }
    let active = checked_stdout(
        "pactl",
        &["list", "short", "source-outputs"],
        "list recording streams",
    )?;
    let stream_ids = active
        .lines()
        .filter_map(|line| line.split_whitespace().next())
        .map(str::to_string)
        .collect();
    finish_input_stream_moves(source_name, stream_ids, |id, target| {
        run_checked(
            "pactl",
            &["move-source-output", id, target],
            &format!("move recording stream {id} to {target}"),
        )
        .map(|_| ())
    })?;
    Ok(())
}

struct OutputSetFailure {
    message: String,
    default_confirmed: bool,
}

impl OutputSetFailure {
    fn before_confirmation(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            default_confirmed: false,
        }
    }

    fn after_confirmation(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            default_confirmed: true,
        }
    }
}

fn output_set_default(sink_name: &str) -> Result<(), OutputSetFailure> {
    if sink_name.is_empty() {
        return Err(OutputSetFailure::before_confirmation(
            "usage: scottland audio output set <sink-name>",
        ));
    }
    let sinks = list_short_names(
        "timeout",
        &["2", "pactl", "list", "short", "sinks"],
        "list audio outputs",
    )
    .map_err(OutputSetFailure::before_confirmation)?;
    if !sinks.iter().any(|name| name == sink_name) {
        return Err(OutputSetFailure::before_confirmation(format!(
            "audio output {sink_name} does not exist"
        )));
    }
    run_checked(
        "timeout",
        &["2", "pactl", "set-default-sink", sink_name],
        "set default audio output",
    )
    .map_err(OutputSetFailure::before_confirmation)?;
    let actual = checked_stdout(
        "timeout",
        &["2", "pactl", "get-default-sink"],
        "read default audio output",
    )
    .map_err(OutputSetFailure::before_confirmation)?;
    if actual != sink_name {
        return Err(OutputSetFailure::before_confirmation(format!(
            "audio server selected output {actual} instead of {sink_name}"
        )));
    }

    let active = checked_stdout(
        "timeout",
        &["2", "pactl", "list", "sink-inputs"],
        "list playback streams",
    )
    .map_err(OutputSetFailure::after_confirmation)?;
    finish_output_stream_moves(sink_name, application_sink_inputs(&active), |id, target| {
        run_checked(
            "timeout",
            &["2", "pactl", "move-sink-input", id, target],
            &format!("move playback stream {id} to {target}"),
        )
        .map(|_| ())
    })?;
    Ok(())
}

fn finish_output_stream_moves<F>(
    sink_name: &str,
    stream_ids: Vec<String>,
    move_stream: F,
) -> Result<(), OutputSetFailure>
where
    F: FnMut(&str, &str) -> Result<(), String>,
{
    move_streams(stream_ids, sink_name, move_stream).map_err(|failures| {
        OutputSetFailure::after_confirmation(format!(
            "default output is {sink_name}, but {}",
            failures.join("; ")
        ))
    })
}

fn finish_output_switch(
    output_set: Result<(), OutputSetFailure>,
    show: impl FnOnce(),
) -> Result<(), String> {
    match output_set {
        Ok(()) => {
            show();
            Ok(())
        }
        Err(failure) => {
            if failure.default_confirmed {
                show();
            }
            Err(failure.message)
        }
    }
}

fn keyboard_mic_mute(action: &str) -> Result<(), String> {
    let value = match action {
        "on" => "1",
        "off" => "0",
        _ => return Err("usage: scottland audio brightness keyboard mute <on|off>".into()),
    };
    let led = Path::new("/sys/class/leds/platform::micmute/brightness");
    if !led.exists() {
        return Ok(());
    }
    let _ = run(
        "brightnessctl",
        &["--device=platform::micmute", "set", value],
    );
    Ok(())
}

fn osd_args(icon: Option<&str>, message: &str, progress: Option<u32>) -> Vec<String> {
    let mut args = vec!["osd".into(), "--message".into(), message.into()];
    if let Some(icon) = icon {
        args.extend(["--icon".into(), icon.into()]);
    }
    if let Some(progress) = progress {
        args.extend(["--progress".into(), progress.to_string()]);
    }
    args
}

fn show_osd(icon: Option<&str>, message: &str, progress: Option<u32>) {
    show_osd_with(OsStr::new("scottland-widget"), icon, message, progress);
}

fn show_osd_with(program: &OsStr, icon: Option<&str>, message: &str, progress: Option<u32>) {
    let output = invoke_osd(program, icon, message, progress);
    match output {
        Ok(output) if output.status.success() => {}
        Ok(output) => eprintln!(
            "scottland-audio: display could not be shown (scottland-widget osd exited {})",
            output.status
        ),
        Err(error) => eprintln!("scottland-audio: display could not be shown: {error}"),
    }
}

fn invoke_osd(
    program: &OsStr,
    icon: Option<&str>,
    message: &str,
    progress: Option<u32>,
) -> io::Result<Output> {
    Command::new(program)
        .args(osd_args(icon, message, progress))
        .output()
}

#[derive(Clone, Debug)]
struct Sink {
    index: u32,
    name: String,
    description: String,
    ports: Vec<Port>,
    volume_percent: Option<u32>,
    node_group: Option<String>,
}

#[derive(Clone, Debug)]
struct Port {
    availability: Option<String>,
}

impl Sink {
    fn available(&self) -> bool {
        self.ports.is_empty()
            || self
                .ports
                .iter()
                .any(|port| port.availability.as_deref() != Some("not available"))
    }

    fn is_filter_chain(&self) -> bool {
        // PipeWire's filter-chain module supplies this generated node group by default.
        self.node_group
            .as_deref()
            .is_some_and(|group| group.starts_with("filter-chain-"))
    }
}

fn parse_sinks(json: &str) -> Result<Vec<Sink>, String> {
    let value: Value = serde_json::from_str(json).map_err(|error| error.to_string())?;
    let array = value
        .as_array()
        .ok_or_else(|| "pactl sink list was not a JSON array".to_string())?;
    array
        .iter()
        .map(|value| {
            let name = value
                .get("name")
                .and_then(Value::as_str)
                .ok_or_else(|| "pactl sink has no name".to_string())?
                .to_string();
            let index = value
                .get("index")
                .and_then(|index| {
                    index
                        .as_u64()
                        .or_else(|| index.as_str().and_then(|text| text.parse().ok()))
                })
                .and_then(|index| u32::try_from(index).ok())
                .ok_or_else(|| format!("pactl sink {name} has no numeric index"))?;
            let description = value
                .get("description")
                .and_then(Value::as_str)
                .or_else(|| {
                    value
                        .get("properties")
                        .and_then(|properties| properties.get("device.description"))
                        .and_then(Value::as_str)
                })
                .unwrap_or(&name)
                .to_string();
            let node_group = value
                .get("properties")
                .and_then(|properties| properties.get("node.group"))
                .and_then(Value::as_str)
                .map(str::to_string);
            let ports = value
                .get("ports")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
                .map(|port| Port {
                    availability: port
                        .get("availability")
                        .and_then(Value::as_str)
                        .map(str::to_string),
                })
                .collect();
            Ok(Sink {
                index,
                name,
                description,
                ports,
                volume_percent: json_volume_percent(value.get("volume")),
                node_group,
            })
        })
        .collect()
}

fn json_volume_percent(value: Option<&Value>) -> Option<u32> {
    let volume = value?.as_object()?.values().next()?;
    percent(volume.get("value_percent")?.as_str()?)
}

fn percent(value: &str) -> Option<u32> {
    value.trim().trim_end_matches('%').parse().ok()
}

#[derive(Clone, Debug, Default)]
struct SinkInput {
    id: Option<String>,
    sink_index: Option<u32>,
    node_name: Option<String>,
    application_name: Option<String>,
}

fn parse_sink_inputs(text: &str) -> Vec<SinkInput> {
    let mut parsed = Vec::new();
    let mut current: Option<SinkInput> = None;
    for line in text.lines() {
        if let Some(id) = line.trim().strip_prefix("Sink Input #") {
            if let Some(input) = current.take() {
                parsed.push(input);
            }
            current = Some(SinkInput {
                id: Some(id.trim().to_string()),
                ..SinkInput::default()
            });
            continue;
        }
        let Some(input) = current.as_mut() else {
            continue;
        };
        let line = line.trim();
        if let Some(value) = line.strip_prefix("Sink:") {
            input.sink_index = value.trim().parse().ok();
        } else if let Some(value) = quoted_property(line, "node.name") {
            input.node_name = Some(value);
        } else if let Some(value) = quoted_property(line, "application.name") {
            input.application_name = Some(value);
        }
    }
    if let Some(input) = current {
        parsed.push(input);
    }
    parsed
}

fn quoted_property(line: &str, property: &str) -> Option<String> {
    let value = line.strip_prefix(property)?.trim_start();
    let value = value.strip_prefix('=')?.trim_start();
    let value = value.strip_prefix('"')?;
    let end = value.rfind('"')?;
    Some(value[..end].replace("\\\"", "\""))
}

fn application_sink_inputs(text: &str) -> Vec<String> {
    parse_sink_inputs(text)
        .into_iter()
        .filter(|input| {
            input.id.is_some()
                && input.application_name.is_some()
                && input.application_name.as_deref() != Some("EasyEffects")
        })
        .filter_map(|input| input.id)
        .collect()
}

#[derive(Default)]
struct AudioGraph {
    sinks_by_index: HashMap<u32, String>,
    sink_inputs: Vec<SinkInput>,
    pw_links: Option<String>,
}

impl AudioGraph {
    fn load() -> Self {
        let sinks = stdout(run("pactl", &["list", "sinks", "short"]));
        let sinks_by_index = sinks
            .lines()
            .filter_map(|line| {
                let mut columns = line.split_whitespace();
                Some((columns.next()?.parse().ok()?, columns.next()?.to_string()))
            })
            .collect();
        let sink_inputs = parse_sink_inputs(&stdout(run("pactl", &["list", "sink-inputs"])));
        Self {
            sinks_by_index,
            sink_inputs,
            pw_links: None,
        }
    }

    fn resolve(&mut self, sink_name: &str) -> String {
        if sink_name.is_empty()
            || sink_name.starts_with("alsa_output.")
            || sink_name.starts_with("bluez_output.")
        {
            return sink_name.to_string();
        }
        let output_name = sink_name
            .strip_prefix("effect_input.")
            .map(|suffix| format!("effect_output.{suffix}"))
            .unwrap_or_else(|| sink_name.to_string());
        for input in &self.sink_inputs {
            let (Some(sink_index), Some(node_name)) =
                (input.sink_index, input.node_name.as_deref())
            else {
                continue;
            };
            let target = self.sinks_by_index.get(&sink_index);
            if node_name == output_name {
                if let Some(target) = target {
                    return target.clone();
                }
            }
            if sink_name == "easyeffects_sink"
                && input.application_name.as_deref() == Some("EasyEffects")
            {
                if let Some(target) = target {
                    return target.clone();
                }
            }
        }
        if sink_name == "easyeffects_sink" {
            if self.pw_links.is_none() {
                self.pw_links = Some(stdout(run("pw-link", &["-l"])));
            }
            if let Some(linked) = self.pw_links.as_deref().and_then(easyeffects_linked_sink) {
                return linked;
            }
            if let Some(configured) = configured_effects_sink() {
                if self.sinks_by_index.values().any(|name| name == &configured) {
                    return configured;
                }
            }
        }
        sink_name.to_string()
    }
}

fn resolved_sink_muted(
    effective_sink: &str,
    selected_sink: &str,
    mut read_mute: impl FnMut(&str) -> Option<bool>,
) -> bool {
    read_mute(effective_sink)
        .or_else(|| {
            (selected_sink != effective_sink)
                .then(|| read_mute(selected_sink))
                .flatten()
        })
        .unwrap_or(false)
}

fn pactl_sink_muted(sink: &str) -> Option<bool> {
    let state = checked_stdout(
        "timeout",
        &["2", "pactl", "get-sink-mute", sink],
        &format!("read mute state for {sink}"),
    )
    .ok()?;
    parse_mute_state(&state)
}

fn parse_mute_state(state: &str) -> Option<bool> {
    let state = state
        .trim()
        .strip_prefix("Mute:")
        .map(str::trim)
        .unwrap_or_else(|| state.trim());
    match state {
        "yes" => Some(true),
        "no" => Some(false),
        _ => None,
    }
}

fn easyeffects_linked_sink(links: &str) -> Option<String> {
    let mut source_is_effects = false;
    for line in links.lines() {
        if line
            .chars()
            .next()
            .is_some_and(|character| !character.is_whitespace())
        {
            let source = line.split(':').next().unwrap_or_default();
            source_is_effects = source.starts_with("ee_");
            continue;
        }
        let trimmed = line.trim();
        let Some(linked_port) = trimmed.strip_prefix("|->") else {
            continue;
        };
        let linked_port = linked_port.trim();
        if !source_is_effects
            || (!linked_port.starts_with("alsa_output.")
                && !linked_port.starts_with("bluez_output."))
        {
            continue;
        }
        if !linked_port.contains(":playback_") {
            continue;
        }
        return linked_port.split(":playback_").next().map(str::to_string);
    }
    None
}

fn configured_effects_sink() -> Option<String> {
    let path = config_home().join("easyeffects/db/easyeffectsrc");
    let content = fs::read_to_string(path).ok()?;
    content.lines().find_map(|line| {
        line.strip_prefix("outputDevice=")
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .map(str::to_string)
    })
}

fn config_home() -> PathBuf {
    env::var_os("XDG_CONFIG_HOME")
        .filter(|path| !path.is_empty())
        .map(PathBuf::from)
        .or_else(|| {
            env::var_os("HOME")
                .filter(|path| !path.is_empty())
                .map(|home| PathBuf::from(home).join(".config"))
        })
        .unwrap_or_else(|| PathBuf::from(".config"))
}

fn output_switch() -> Result<(), String> {
    let raw = stdout(run(
        "timeout",
        &["2", "pactl", "-f", "json", "list", "sinks"],
    ));
    let sinks = parse_sinks(&raw).unwrap_or_default();
    let mut graph = AudioGraph::load();
    let candidates = switch_candidates(&sinks, &mut graph);
    if candidates.is_empty() {
        show_osd(None, "No audio devices found", None);
        return Err("no audio devices found".into());
    }

    let current = checked_stdout(
        "timeout",
        &["2", "pactl", "get-default-sink"],
        "read default audio output",
    )?;
    let next = candidates[next_sink_index(&candidates, &current)];
    let effective_sink = graph.resolve(&next.name);
    let volume = pactl_volume_percent(&effective_sink)
        .or(next.volume_percent)
        .unwrap_or(0);
    let muted = resolved_sink_muted(&effective_sink, &next.name, pactl_sink_muted);
    let output_set = if next.name == current {
        Ok(())
    } else {
        output_set_default(&next.name)
    };
    finish_output_switch(output_set, || {
        show_osd(Some(volume_icon(volume, muted)), &next.description, None)
    })
}

fn switch_candidates<'a>(sinks: &'a [Sink], graph: &mut AudioGraph) -> Vec<&'a Sink> {
    let fronted: BTreeSet<String> = sinks
        .iter()
        .filter(|sink| sink.is_filter_chain())
        .filter_map(|sink| {
            let resolved = graph.resolve(&sink.name);
            (resolved != sink.name).then_some(resolved)
        })
        .collect();
    let mut candidates = sinks
        .iter()
        .filter(|sink| sink.available() && !fronted.contains(&sink.name))
        .collect::<Vec<_>>();
    candidates.sort_by_key(|sink| sink.index);
    candidates
}

fn next_sink_index(candidates: &[&Sink], current: &str) -> usize {
    candidates
        .iter()
        .position(|sink| sink.name == current)
        .map_or(0, |index| (index + 1) % candidates.len())
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum VolumeAction {
    MuteToggle,
    Adjust { raise: bool, amount: u32 },
}

fn parse_volume_action(action: &str) -> Result<VolumeAction, String> {
    match action {
        "raise" => Ok(VolumeAction::Adjust {
            raise: true,
            amount: 5,
        }),
        "lower" => Ok(VolumeAction::Adjust {
            raise: false,
            amount: 5,
        }),
        "mute-toggle" => Ok(VolumeAction::MuteToggle),
        _ => {
            let (raise, amount) = if let Some(amount) = action.strip_prefix('+') {
                (true, amount)
            } else if let Some(amount) = action.strip_prefix('-') {
                (false, amount)
            } else {
                return Err(USAGE.to_string());
            };
            if amount.is_empty() || !amount.bytes().all(|byte| byte.is_ascii_digit()) {
                return Err(USAGE.to_string());
            }
            let amount = amount
                .parse::<u32>()
                .map_err(|_| format!("volume step is too large: {action}"))?;
            Ok(VolumeAction::Adjust { raise, amount })
        }
    }
}

fn adjusted_volume(current: u32, raise: bool, amount: u32) -> u32 {
    if raise {
        current.saturating_add(amount).min(100)
    } else {
        current.saturating_sub(amount)
    }
}

fn volume_icon_state(volume: u32, muted: bool) -> &'static str {
    if muted || volume == 0 {
        "muted"
    } else if volume <= 33 {
        "low"
    } else if volume <= 66 {
        "medium"
    } else {
        "high"
    }
}

fn volume_icon(volume: u32, muted: bool) -> &'static str {
    match volume_icon_state(volume, muted) {
        "muted" => "audio-volume-muted",
        "low" => "audio-volume-low",
        "medium" => "audio-volume-medium",
        _ => "audio-volume-high",
    }
}

fn volume_osd(volume: u32, muted: bool) -> (&'static str, &'static str, u32) {
    (
        if muted || volume == 0 {
            "audio-volume-muted"
        } else {
            "audio-volume-high"
        },
        if muted { "Muted" } else { "Volume" },
        volume.min(100),
    )
}

fn microphone_osd(muted: bool) -> (&'static str, &'static str) {
    if muted {
        ("microphone-sensitivity-muted", "Microphone muted")
    } else {
        ("audio-input-microphone", "Microphone on")
    }
}

fn pactl_volume_percent(sink: &str) -> Option<u32> {
    let text = stdout(run("timeout", &["2", "pactl", "get-sink-volume", sink]));
    text.split_whitespace()
        .find_map(|value| value.strip_suffix('%').and_then(|value| value.parse().ok()))
}

fn checked_pactl_volume_percent(sink: &str) -> Result<u32, String> {
    let text = checked_stdout(
        "timeout",
        &["2", "pactl", "get-sink-volume", sink],
        &format!("read volume for {sink}"),
    )?;
    text.split_whitespace()
        .find_map(|value| value.strip_suffix('%').and_then(|value| value.parse().ok()))
        .ok_or_else(|| format!("could not read volume for {sink}"))
}

fn output_volume(action: &str) -> Result<(), String> {
    let action = parse_volume_action(action)?;
    let mut graph = AudioGraph::load();
    let sink = graph.resolve(&checked_default_sink_name()?);
    if sink.is_empty() {
        return Err("could not resolve an audio sink to control".into());
    }
    if action == VolumeAction::MuteToggle {
        if !allow_mute_toggle(&sink)? {
            return Ok(());
        }
    } else if let VolumeAction::Adjust { raise, amount } = action {
        let current = checked_pactl_volume_percent(&sink)?;
        let next = adjusted_volume(current, raise, amount);
        run_checked(
            "pactl",
            &["set-sink-mute", &sink, "0"],
            &format!("unmute output {sink}"),
        )?;
        run_checked(
            "pactl",
            &["set-sink-volume", &sink, &format!("{next}%")],
            &format!("set volume for {sink}"),
        )?;
    }
    let volume = checked_pactl_volume_percent(&sink)?;
    let muted = checked_stdout("pactl", &["get-sink-mute", &sink], "read output mute state")?
        .contains("yes");
    let (icon, message, progress) = volume_osd(volume, muted);
    show_osd(Some(icon), message, Some(progress));
    Ok(())
}

unsafe extern "C" {
    fn flock(fd: i32, operation: i32) -> i32;
}

const LOCK_EX: i32 = 2;

fn allow_mute_toggle(sink: &str) -> Result<bool, String> {
    let runtime = scottland::dirs::runtime_dir();
    fs::create_dir_all(&runtime).map_err(|error| format!("mute-toggle debounce: {error}"))?;
    allow_mute_toggle_in(&runtime, timestamp_ms, || {
        run_checked(
            "pactl",
            &["set-sink-mute", sink, "toggle"],
            &format!("toggle output mute for {sink}"),
        )?;
        Ok(timestamp_ms())
    })
}

fn timestamp_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis() as u64
}

fn allow_mute_toggle_in(
    runtime: &Path,
    now: impl FnOnce() -> u64,
    toggle: impl FnOnce() -> Result<u64, String>,
) -> Result<bool, String> {
    let state_path = runtime.join("scottland-audio-output-volume-mute-toggle.last");
    let mut state = OpenOptions::new()
        .create(true)
        .truncate(false)
        .read(true)
        .write(true)
        .open(state_path)
        .map_err(|error| format!("mute-toggle debounce: {error}"))?;
    let locked = unsafe { flock(state.as_raw_fd(), LOCK_EX) };
    if locked != 0 {
        let error = io::Error::last_os_error();
        return Err(format!("mute-toggle debounce: {error}"));
    }
    let checked_at = now();
    let mut contents = String::new();
    state
        .read_to_string(&mut contents)
        .map_err(|error| format!("mute-toggle debounce: {error}"))?;
    let last = contents.trim().parse::<u64>().unwrap_or(0);
    if checked_at.saturating_sub(last) < 250 {
        return Ok(false);
    }
    let accepted_at = toggle()?;
    state
        .seek(SeekFrom::Start(0))
        .map_err(|error| format!("mute-toggle debounce: {error}"))?;
    state
        .set_len(0)
        .map_err(|error| format!("mute-toggle debounce: {error}"))?;
    writeln!(state, "{accepted_at}").map_err(|error| format!("mute-toggle debounce: {error}"))?;
    state
        .sync_data()
        .map_err(|error| format!("mute-toggle debounce: {error}"))?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(unix)]
    #[test]
    fn widget_osd_receives_exact_audio_call_arguments() {
        use std::os::unix::fs::PermissionsExt;

        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let directory = env::temp_dir().join(format!(
            "scottland-audio-osd-{}-{nonce}",
            std::process::id()
        ));
        fs::create_dir_all(&directory).unwrap();
        let program = directory.join("scottland-widget");
        fs::write(&program, "#!/bin/sh\nprintf '%s\\n' \"$@\"\n").unwrap();
        fs::set_permissions(&program, fs::Permissions::from_mode(0o755)).unwrap();

        let cases = [
            (
                Some("audio-volume-high"),
                "Volume",
                Some(45),
                vec![
                    "osd",
                    "--message",
                    "Volume",
                    "--icon",
                    "audio-volume-high",
                    "--progress",
                    "45",
                ],
            ),
            (
                Some("microphone-sensitivity-muted"),
                "Microphone muted",
                None,
                vec![
                    "osd",
                    "--message",
                    "Microphone muted",
                    "--icon",
                    "microphone-sensitivity-muted",
                ],
            ),
            (
                Some("audio-volume-low"),
                "Headphones",
                None,
                vec![
                    "osd",
                    "--message",
                    "Headphones",
                    "--icon",
                    "audio-volume-low",
                ],
            ),
            (
                None,
                "No audio devices found",
                None,
                vec!["osd", "--message", "No audio devices found"],
            ),
        ];

        for (icon, message, progress, expected) in cases {
            let output = invoke_osd(program.as_os_str(), icon, message, progress).unwrap();
            assert!(output.status.success());
            let received = String::from_utf8(output.stdout).unwrap();
            assert_eq!(received.lines().collect::<Vec<_>>(), expected);
        }

        fs::remove_dir_all(directory).unwrap();
    }
}
