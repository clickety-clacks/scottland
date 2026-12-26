use super::{Ctl, Result, print_json};
use serde_json::{Value, json};

const USAGE: &str = "usage: scottland-ctl transparency toggle | status [window-id]";
const METHOD: &str = "scottland/transparency";

pub(super) fn run(args: &[String]) -> Result<u8> {
    let reply =
        dispatch(args, |request| Ctl::connect()?.call(METHOD, request)).map_err(one_line_error)?;
    print_json(reply)
}

fn one_line_error(error: String) -> String {
    let message = error
        .lines()
        .next()
        .map(str::trim)
        .filter(|message| !message.is_empty())
        .unwrap_or("transparency request failed");
    message.chars().take(160).collect()
}

fn dispatch(args: &[String], call: impl FnOnce(Value) -> Result<Value>) -> Result<Value> {
    let (request, requested_window) = request(args)?;
    let reply = call(request)?;
    checked_reply(reply, requested_window)
}

fn request(args: &[String]) -> Result<(Value, Option<i64>)> {
    match args {
        [action] if action == "toggle" => Ok((json!({"action": "toggle"}), None)),
        [action] if action == "status" => Ok((json!({"action": "status"}), None)),
        [action, window] if action == "status" => {
            let id = parse_window_id(window)?;
            Ok((json!({"action": "status", "window": id}), Some(id)))
        }
        _ => Err(USAGE.to_string()),
    }
}

fn parse_window_id(value: &str) -> Result<i64> {
    if value.is_empty() || !value.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err("window id must be a positive integer".to_string());
    }
    let id = value
        .parse::<i64>()
        .map_err(|_| "window id is too large".to_string())?;
    if id <= 0 {
        return Err("window id must be a positive integer".to_string());
    }
    Ok(id)
}

fn checked_reply(reply: Value, requested_window: Option<i64>) -> Result<Value> {
    if let Some(error) = reply.get("error") {
        let reason = error
            .as_str()
            .and_then(|message| message.lines().next())
            .map(str::trim)
            .filter(|message| !message.is_empty())
            .unwrap_or("the compositor rejected the request");
        return Err(format!("transparency request failed: {reason}"));
    }
    if reply.get("result").and_then(Value::as_str) != Some("ok") {
        return Err("Wayfire returned an invalid transparency response".to_string());
    }
    let window = reply
        .get("window")
        .and_then(Value::as_i64)
        .filter(|window| *window > 0)
        .ok_or_else(|| "Wayfire returned an invalid transparency response".to_string())?;
    if requested_window.is_some_and(|requested| requested != window) {
        return Err("Wayfire returned a different transparency window".to_string());
    }
    match reply.get("override").and_then(Value::as_str) {
        Some("none" | "opaque" | "translucent") => Ok(reply),
        _ => Err("Wayfire returned an invalid transparency response".to_string()),
    }
}
