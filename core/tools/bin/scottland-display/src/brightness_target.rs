#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Step {
    Increase(u8),
    Decrease(u8),
    Set(u8),
}

/// Calculate the DS3 target for a `+N%`, `N%-`, or `N%` brightness step.
///
/// Returns `None` when the step does not match the contract's 1–100 integer form.
pub fn brightness_target_percent(current_percent: u8, step: &str) -> Option<u8> {
    let step = parse_step(step)?;
    let current = i16::from(current_percent);
    let amount = match step {
        Step::Increase(amount) => i16::from(amount),
        Step::Decrease(amount) => i16::from(amount),
        Step::Set(amount) => i16::from(amount),
    };

    let target = match step {
        Step::Increase(5) if current < 5 => current + 1,
        Step::Increase(_) => current + amount,
        Step::Decrease(5) if current <= 5 => current - 1,
        Step::Decrease(_) => current - amount,
        Step::Set(_) => amount,
    };

    Some(target.clamp(1, 100) as u8)
}

fn parse_step(step: &str) -> Option<Step> {
    if let Some(value) = step.strip_prefix('+') {
        let value = value.strip_suffix('%')?;
        return parse_amount(value).map(Step::Increase);
    }
    if let Some(value) = step.strip_suffix("%-") {
        return parse_amount(value).map(Step::Decrease);
    }
    if let Some(value) = step.strip_suffix('%') {
        return parse_amount(value).map(Step::Set);
    }
    None
}

fn parse_amount(value: &str) -> Option<u8> {
    if value.is_empty() || !value.bytes().all(|byte| byte.is_ascii_digit()) {
        return None;
    }
    let amount = value.parse::<u8>().ok()?;
    (1..=100).contains(&amount).then_some(amount)
}
