mod backend;

pub use backend::{Radio, SystemBackend};

use std::ffi::OsString;
use std::time::Duration;

const USAGE: &str = "usage: scottland-bluetooth power on|off|toggle|is-on\n\
       scottland-bluetooth device pair|connect|disconnect|forget ADDRESS\n\
       scottland-bluetooth unblock\n";

const RADIO_WAIT: Duration = Duration::from_secs(2);
const CONTROLLER_POWER_WAIT: Duration = Duration::from_secs(5);
const DEVICE_OPERATION_WAIT: Duration = Duration::from_secs(20);
const DISCONNECT_WAIT: Duration = Duration::from_secs(10);
const PROPERTY_TIMEOUT: Duration = Duration::from_secs(2);

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Adapter {
    pub path: String,
    pub powered: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Device {
    pub address: String,
    pub paired: bool,
    pub trusted: bool,
    pub connected: bool,
}

pub trait Backend {
    fn request_radio_block(&mut self, blocked: bool) -> Result<(), String>;
    fn radios(&mut self) -> Result<Vec<Radio>, String>;
    fn adapters(&mut self, timeout: Duration) -> Result<Vec<Adapter>, String>;
    fn set_default_adapter_power(&mut self, powered: bool, timeout: Duration)
    -> Result<(), String>;
    fn device(&mut self, address: &str, timeout: Duration) -> Result<Option<Device>, String>;
    fn pair(&mut self, address: &str, timeout: Duration) -> Result<(), String>;
    fn trust(&mut self, address: &str, timeout: Duration) -> Result<(), String>;
    fn connect(&mut self, address: &str, timeout: Duration) -> Result<(), String>;
    fn disconnect(&mut self, address: &str, timeout: Duration) -> Result<(), String>;
    fn remove(&mut self, address: &str, timeout: Duration) -> Result<(), String>;
}

pub trait Waiter {
    fn wait_for<F>(&mut self, timeout: Duration, condition: F) -> Result<bool, String>
    where
        F: FnMut(Duration) -> Result<bool, String>;
}

#[derive(Default)]
pub struct SystemWaiter;

impl Waiter for SystemWaiter {
    fn wait_for<F>(&mut self, timeout: Duration, mut condition: F) -> Result<bool, String>
    where
        F: FnMut(Duration) -> Result<bool, String>,
    {
        let deadline = std::time::Instant::now() + timeout;
        loop {
            let remaining = deadline.saturating_duration_since(std::time::Instant::now());
            if remaining.is_zero() {
                return Ok(false);
            }
            if condition(remaining)? {
                return Ok(true);
            }

            let remaining = deadline.saturating_duration_since(std::time::Instant::now());
            if remaining.is_zero() {
                return Ok(false);
            }
            std::thread::sleep(remaining.min(Duration::from_millis(100)));
        }
    }
}

#[derive(Debug, PartialEq, Eq)]
pub struct Output {
    pub status: u8,
    pub stdout: String,
    pub stderr: String,
}

impl Output {
    fn success(stdout: String) -> Self {
        Self {
            status: 0,
            stdout,
            stderr: String::new(),
        }
    }

    fn failure(message: String) -> Self {
        Self {
            status: 1,
            stdout: String::new(),
            stderr: format!("{message}\n"),
        }
    }

    fn usage() -> Self {
        Self {
            status: 2,
            stdout: String::new(),
            stderr: USAGE.to_string(),
        }
    }
}

#[derive(Clone)]
enum Command {
    Power(PowerAction),
    Device(DeviceAction, String),
    Unblock,
}

#[derive(Clone, Copy)]
enum PowerAction {
    On,
    Off,
    Toggle,
    IsOn,
}

#[derive(Clone, Copy)]
enum DeviceAction {
    Pair,
    Connect,
    Disconnect,
    Forget,
}

fn parse(args: &[OsString]) -> Option<Command> {
    let args = args
        .iter()
        .map(|argument| argument.to_str())
        .collect::<Option<Vec<_>>>()?;
    match args.as_slice() {
        ["power", "on"] => Some(Command::Power(PowerAction::On)),
        ["power", "off"] => Some(Command::Power(PowerAction::Off)),
        ["power", "toggle"] => Some(Command::Power(PowerAction::Toggle)),
        ["power", "is-on"] => Some(Command::Power(PowerAction::IsOn)),
        ["device", action, address] if valid_address(address) => {
            let action = match *action {
                "pair" => DeviceAction::Pair,
                "connect" => DeviceAction::Connect,
                "disconnect" => DeviceAction::Disconnect,
                "forget" => DeviceAction::Forget,
                _ => return None,
            };
            Some(Command::Device(action, (*address).to_string()))
        }
        ["unblock"] => Some(Command::Unblock),
        _ => None,
    }
}

fn valid_address(address: &str) -> bool {
    let bytes = address.as_bytes();
    bytes.len() == 17
        && bytes.iter().enumerate().all(|(index, byte)| {
            if matches!(index, 2 | 5 | 8 | 11 | 14) {
                *byte == b':'
            } else {
                byte.is_ascii_hexdigit()
            }
        })
}

pub fn execute(args: &[OsString], backend: &mut impl Backend, waiter: &mut impl Waiter) -> Output {
    let Some(command) = parse(args) else {
        return Output::usage();
    };

    match command {
        Command::Power(PowerAction::On) => output_without_stdout(power_on(backend, waiter)),
        Command::Power(PowerAction::Off) => output_without_stdout(power_off(backend)),
        Command::Power(PowerAction::Toggle) => output_without_stdout(toggle(backend, waiter)),
        Command::Power(PowerAction::IsOn) => match is_on(backend, PROPERTY_TIMEOUT) {
            Ok(true) => Output::success(String::new()),
            Ok(false) => Output {
                status: 1,
                stdout: String::new(),
                stderr: String::new(),
            },
            Err(message) => Output::failure(message),
        },
        Command::Device(action, address) => {
            output_without_stdout(device_action(action, &address, backend, waiter))
        }
        Command::Unblock => match unblock(backend) {
            Ok(stdout) => Output::success(stdout),
            Err((stdout, message)) => Output {
                status: 1,
                stdout,
                stderr: format!("{message}\n"),
            },
        },
    }
}

fn output_without_stdout(result: Result<(), String>) -> Output {
    match result {
        Ok(()) => Output::success(String::new()),
        Err(message) => Output::failure(message),
    }
}

fn is_on(backend: &mut impl Backend, timeout: Duration) -> Result<bool, String> {
    backend
        .adapters(timeout)
        .map(|adapters| adapters.iter().any(|adapter| adapter.powered))
        .map_err(|error| format!("could not read Bluetooth adapters: {error}"))
}

fn power_on(backend: &mut impl Backend, waiter: &mut impl Waiter) -> Result<(), String> {
    let lift_error = backend.request_radio_block(false).err();
    let radios = backend.radios().map_err(|error| {
        let mut message = format!("could not read Bluetooth radio state: {error}");
        append_reason(
            &mut message,
            "radio unblock request failed",
            lift_error.as_deref(),
        );
        message
    })?;

    if radios.iter().any(|radio| radio.soft_blocked) {
        let mut message = "Bluetooth radio is still soft blocked".to_string();
        append_reason(
            &mut message,
            "radio unblock request failed",
            lift_error.as_deref(),
        );
        return Err(message);
    }

    if waiter
        .wait_for(RADIO_WAIT, |remaining| is_on(backend, remaining))
        .map_err(|error| format!("could not check Bluetooth power: {error}"))?
    {
        return Ok(());
    }

    let power_error = backend
        .set_default_adapter_power(true, CONTROLLER_POWER_WAIT)
        .err();

    if waiter
        .wait_for(RADIO_WAIT, |remaining| is_on(backend, remaining))
        .map_err(|error| format!("could not check Bluetooth power: {error}"))?
    {
        return Ok(());
    }

    let mut message = "Bluetooth adapter did not come up".to_string();
    append_reason(
        &mut message,
        "controller power request failed",
        power_error.as_deref(),
    );
    Err(message)
}

fn power_off(backend: &mut impl Backend) -> Result<(), String> {
    backend
        .request_radio_block(true)
        .map_err(|error| format!("could not block Bluetooth radios: {error}"))
}

fn toggle(backend: &mut impl Backend, waiter: &mut impl Waiter) -> Result<(), String> {
    if is_on(backend, PROPERTY_TIMEOUT)? {
        power_off(backend)
    } else {
        power_on(backend, waiter)
    }
}

fn unblock(backend: &mut impl Backend) -> Result<String, (String, String)> {
    let request_error = backend.request_radio_block(false).err();
    let radios = backend.radios().map_err(|error| {
        let mut message = format!("could not read Bluetooth radio state: {error}");
        append_reason(
            &mut message,
            "radio unblock request failed",
            request_error.as_deref(),
        );
        (String::new(), message)
    })?;

    let report = radios
        .iter()
        .map(|radio| {
            format!(
                "{}: soft blocked: {}; hard blocked: {}\n",
                radio.name,
                yes_no(radio.soft_blocked),
                yes_no(radio.hard_blocked)
            )
        })
        .collect::<String>();

    if radios.is_empty() {
        let mut message = "no Bluetooth radios were found".to_string();
        append_reason(
            &mut message,
            "radio unblock request failed",
            request_error.as_deref(),
        );
        return Err((String::new(), message));
    }

    if radios
        .iter()
        .any(|radio| radio.soft_blocked || radio.hard_blocked)
    {
        let mut message = "one or more Bluetooth radios remain blocked".to_string();
        append_reason(
            &mut message,
            "radio unblock request failed",
            request_error.as_deref(),
        );
        return Err((report, message));
    }

    Ok(report)
}

fn device_action(
    action: DeviceAction,
    address: &str,
    backend: &mut impl Backend,
    waiter: &mut impl Waiter,
) -> Result<(), String> {
    if matches!(
        action,
        DeviceAction::Pair | DeviceAction::Connect | DeviceAction::Forget
    ) && !is_on(backend, PROPERTY_TIMEOUT)?
    {
        power_on(backend, waiter)?;
    }

    match action {
        DeviceAction::Pair => pair_device(address, backend),
        DeviceAction::Connect => connect_device(address, backend),
        DeviceAction::Disconnect => disconnect_device(address, backend),
        DeviceAction::Forget => forget_device(address, backend),
    }
}

fn pair_device(address: &str, backend: &mut impl Backend) -> Result<(), String> {
    let pair_error = backend.pair(address, DEVICE_OPERATION_WAIT).err();
    let trust_error = backend.trust(address, PROPERTY_TIMEOUT).err();
    let connect_error = backend.connect(address, DEVICE_OPERATION_WAIT).err();
    let device = backend.device(address, PROPERTY_TIMEOUT).map_err(|error| {
        let mut message = format!("could not read back device {address}: {error}");
        append_reason(&mut message, "pair request failed", pair_error.as_deref());
        append_reason(&mut message, "trust request failed", trust_error.as_deref());
        append_reason(
            &mut message,
            "connect request failed",
            connect_error.as_deref(),
        );
        message
    })?;

    let mut unmet = Vec::new();
    let paired = device.as_ref().is_some_and(|device| device.paired);
    let trusted = device.as_ref().is_some_and(|device| device.trusted);
    let connected = device.as_ref().is_some_and(|device| device.connected);
    if !paired {
        unmet.push(state_failure("paired", pair_error.as_deref()));
    }
    if !trusted {
        unmet.push(state_failure("trusted", trust_error.as_deref()));
    }
    if !connected {
        unmet.push(state_failure("connected", connect_error.as_deref()));
    }
    if unmet.is_empty() {
        Ok(())
    } else {
        Err(format!("device {address} is not {}", unmet.join("; not ")))
    }
}

fn connect_device(address: &str, backend: &mut impl Backend) -> Result<(), String> {
    let trust_error = backend.trust(address, PROPERTY_TIMEOUT).err();
    let connect_error = backend.connect(address, DEVICE_OPERATION_WAIT).err();
    let device = backend.device(address, PROPERTY_TIMEOUT).map_err(|error| {
        let mut message = format!("could not read back device {address}: {error}");
        append_reason(&mut message, "trust request failed", trust_error.as_deref());
        append_reason(
            &mut message,
            "connect request failed",
            connect_error.as_deref(),
        );
        message
    })?;

    let trusted = device.as_ref().is_some_and(|device| device.trusted);
    let connected = device.as_ref().is_some_and(|device| device.connected);
    let mut unmet = Vec::new();
    if !trusted {
        unmet.push(state_failure("trusted", trust_error.as_deref()));
    }
    if !connected {
        unmet.push(state_failure("connected", connect_error.as_deref()));
    }
    if unmet.is_empty() {
        Ok(())
    } else {
        Err(format!("device {address} is not {}", unmet.join("; not ")))
    }
}

fn disconnect_device(address: &str, backend: &mut impl Backend) -> Result<(), String> {
    let disconnect_error = backend.disconnect(address, DISCONNECT_WAIT).err();
    let device = backend.device(address, PROPERTY_TIMEOUT).map_err(|error| {
        let mut message = format!("could not read back device {address}: {error}");
        append_reason(
            &mut message,
            "disconnect request failed",
            disconnect_error.as_deref(),
        );
        message
    })?;

    if device.as_ref().is_none_or(|device| !device.connected) {
        Ok(())
    } else {
        let mut message = format!("device {address} remains connected");
        append_reason(
            &mut message,
            "disconnect request failed",
            disconnect_error.as_deref(),
        );
        Err(message)
    }
}

fn forget_device(address: &str, backend: &mut impl Backend) -> Result<(), String> {
    let disconnect_error = backend.disconnect(address, DISCONNECT_WAIT).err();
    let remove_error = backend.remove(address, DISCONNECT_WAIT).err();
    let device = backend.device(address, PROPERTY_TIMEOUT).map_err(|error| {
        let mut message = format!("could not read back device {address}: {error}");
        append_reason(
            &mut message,
            "disconnect request failed",
            disconnect_error.as_deref(),
        );
        append_reason(
            &mut message,
            "remove request failed",
            remove_error.as_deref(),
        );
        message
    })?;

    if device.as_ref().is_none_or(|device| !device.paired) {
        Ok(())
    } else {
        let mut message = format!("device {address} is still known");
        append_reason(
            &mut message,
            "disconnect request failed",
            disconnect_error.as_deref(),
        );
        append_reason(
            &mut message,
            "remove request failed",
            remove_error.as_deref(),
        );
        Err(message)
    }
}

fn state_failure(state: &str, request_error: Option<&str>) -> String {
    match request_error {
        Some(error) => format!("{state} (request failed: {error})"),
        None => state.to_string(),
    }
}

fn append_reason(message: &mut String, label: &str, reason: Option<&str>) {
    if let Some(reason) = reason {
        message.push_str(&format!("; {label}: {reason}"));
    }
}

fn yes_no(value: bool) -> &'static str {
    if value { "yes" } else { "no" }
}
