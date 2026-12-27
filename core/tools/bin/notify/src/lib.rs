//! Notification helpers that use the freedesktop notification interface.

pub mod hooks;
pub mod notification;
pub mod reminder;
pub mod waiter;

use std::future::Future;
use std::time::{Duration, Instant};

use async_io::Timer;
use futures_lite::future;
use zbus::{Proxy, connection::Builder as ConnectionBuilder};

const NOTIFICATIONS: &str = "org.freedesktop.Notifications";
const NOTIFICATIONS_PATH: &str = "/org/freedesktop/Notifications";
const NOTIFICATIONS_INTERFACE: &str = "org.freedesktop.Notifications";
const POLL_INTERVAL: Duration = Duration::from_millis(100);

/// Parse the optional timeout used by `notification-wait`.
pub fn parse_wait_timeout(args: &[String]) -> Result<u64, String> {
    match args {
        [] => Ok(10),
        [timeout] => timeout
            .parse::<u64>()
            .map_err(|_| "timeout must be a non-negative integer number of seconds".to_string()),
        _ => Err("usage: scottland-notify wait [timeout-seconds]".to_string()),
    }
}

/// Wait for the standard notification server to answer GetServerInformation.
///
/// The probe is attempted ten times per timeout second, matching the upstream
/// helper's 100 ms polling interval. The probe and sleeper are injected so the
/// timing and retry behavior can be tested without a live desktop bus.
pub fn wait_for_server<P, S>(timeout_seconds: u64, probe: &mut P, sleeper: &mut S) -> bool
where
    P: ServerProbe,
    S: Sleeper,
{
    let mut clock = MonotonicWaitClock::default();
    wait_for_server_with_clock(timeout_seconds, probe, sleeper, &mut clock)
}

fn wait_for_server_with_clock<P, S, C>(
    timeout_seconds: u64,
    probe: &mut P,
    sleeper: &mut S,
    clock: &mut C,
) -> bool
where
    P: ServerProbe,
    S: Sleeper,
    C: WaitClock,
{
    let timeout = Duration::from_secs(timeout_seconds);
    let started = clock.elapsed();
    loop {
        let elapsed = clock.elapsed().saturating_sub(started);
        let remaining = timeout.saturating_sub(elapsed);
        if remaining.is_zero() {
            return false;
        }

        let ready = probe.ready(remaining);
        let elapsed = clock.elapsed().saturating_sub(started);
        if ready {
            return elapsed <= timeout;
        }

        let remaining = timeout.saturating_sub(elapsed);
        if remaining.is_zero() {
            return false;
        }
        sleeper.sleep(POLL_INTERVAL.min(remaining));
    }
}

pub trait ServerProbe {
    fn ready(&mut self, timeout: Duration) -> bool;
}

pub trait Sleeper {
    fn sleep(&mut self, duration: Duration);
}

trait WaitClock {
    fn elapsed(&mut self) -> Duration;
}

#[derive(Default)]
struct MonotonicWaitClock {
    started: Option<Instant>,
}

impl WaitClock for MonotonicWaitClock {
    fn elapsed(&mut self) -> Duration {
        let started = *self.started.get_or_insert_with(Instant::now);
        started.elapsed()
    }
}

pub struct SystemServerProbe {
    connection: Option<zbus::Connection>,
}

impl Default for SystemServerProbe {
    fn default() -> Self {
        Self { connection: None }
    }
}

impl ServerProbe for SystemServerProbe {
    fn ready(&mut self, timeout: Duration) -> bool {
        if timeout.is_zero() {
            return false;
        }
        let probe_started = Instant::now();
        let probe_timeout = timeout.min(POLL_INTERVAL);
        if self.connection.is_none() {
            let connection = async {
                Some(
                    ConnectionBuilder::session()
                        .ok()?
                        .method_timeout(probe_timeout)
                        .build()
                        .await
                        .ok()?,
                )
            };
            self.connection = future::block_on(with_timeout(probe_timeout, connection)).flatten();
        }
        let remaining = probe_timeout.saturating_sub(probe_started.elapsed());
        if remaining.is_zero() {
            return false;
        }
        let Some(connection) = self.connection.as_ref() else {
            return false;
        };

        let call = async {
            let proxy = Proxy::new(
                connection,
                NOTIFICATIONS,
                NOTIFICATIONS_PATH,
                NOTIFICATIONS_INTERFACE,
            )
            .await
            .ok()?;
            let reply = proxy.call_method("GetServerInformation", &()).await.ok()?;
            reply
                .body()
                .deserialize::<(String, String, String, String)>()
                .ok()
        };
        future::block_on(with_timeout(remaining, call))
            .flatten()
            .is_some()
    }
}

async fn with_timeout<F>(timeout: Duration, future: F) -> Option<F::Output>
where
    F: Future,
{
    if timeout.is_zero() {
        return None;
    }
    race_with_timeout(future, Timer::after(timeout)).await
}

async fn race_with_timeout<F, T>(future: F, timeout: T) -> Option<F::Output>
where
    F: Future,
    T: Future,
{
    future::race(async { Some(future.await) }, async {
        timeout.await;
        None
    })
    .await
}

#[derive(Default)]
pub struct SystemSleeper;

impl Sleeper for SystemSleeper {
    fn sleep(&mut self, duration: Duration) {
        std::thread::sleep(duration);
    }
}
