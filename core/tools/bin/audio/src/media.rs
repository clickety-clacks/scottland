use async_io::Timer;
use futures_lite::future::{block_on, race};
use scottland::session::{self, Session};
use std::env;
use std::fs;
use std::io;
use std::path::PathBuf;
use std::time::{Duration, Instant};
use zbus::blocking::connection::Builder;
use zbus::blocking::fdo::DBusProxy;
use zbus::blocking::{Connection, Proxy};
use zbus::proxy::CacheProperties;

const PREFIX: &str = "org.mpris.MediaPlayer2.";
const PATH: &str = "/org/mpris/MediaPlayer2";
const ROOT: &str = "org.mpris.MediaPlayer2";
const PLAYER: &str = "org.mpris.MediaPlayer2.Player";
const CONFIRMATION: Duration = Duration::from_secs(2);
const POLL_INTERVAL: Duration = Duration::from_millis(50);

struct Player<'a> {
    name: String,
    proxy: Proxy<'a>,
    status: String,
}

impl Player<'_> {
    fn read_status(&mut self) -> Result<(), zbus::Error> {
        self.status = self.proxy.get_property("PlaybackStatus")?;
        Ok(())
    }

    fn request(&self, method: &str) -> Result<(), String> {
        self.proxy
            .call::<_, _, ()>(method, &())
            .map_err(|error| self.request_error(method, &error))
    }

    fn request_error(&self, method: &str, error: &zbus::Error) -> String {
        if matches!(error, zbus::Error::MethodError(..)) {
            format!("{} refused {method}: {error}", self.name)
        } else {
            format!("{} could not confirm {method}: {error}", self.name)
        }
    }

    fn confirm(&mut self, method: &str, status: &str) -> Result<(), String> {
        let deadline = Instant::now() + CONFIRMATION;
        let timeout = || {
            format!(
                "{} did not confirm {} within 2 seconds",
                self.name,
                status.to_ascii_lowercase()
            )
        };
        let outcome = block_on(race(
            async {
                self.proxy.inner().call::<_, _, ()>(method, &()).await?;
                loop {
                    if let Ok(observed) = self
                        .proxy
                        .inner()
                        .get_property::<String>("PlaybackStatus")
                        .await
                    {
                        if observed == status {
                            return Ok::<_, zbus::Error>(observed);
                        }
                    }
                    Timer::after(POLL_INTERVAL).await;
                }
            },
            async {
                Timer::at(deadline).await;
                Err(zbus::Error::from(io::Error::new(
                    io::ErrorKind::TimedOut,
                    "playback confirmation deadline",
                )))
            },
        ));
        match outcome {
            Ok(observed) if Instant::now() <= deadline => {
                self.status = observed;
                Ok(())
            }
            Err(zbus::Error::InputOutput(error)) if error.kind() == io::ErrorKind::TimedOut => {
                Err(timeout())
            }
            Err(error) => Err(self.request_error(method, &error)),
            Ok(_) => Err(timeout()),
        }
    }
}

struct Selection {
    path: PathBuf,
    session_pid: String,
}

impl Selection {
    fn for_session(session: &Session) -> Result<Self, String> {
        let session_pid = session
            .var("SCOTTLAND_SESSION_PID")
            .and_then(|pid| pid.to_str())
            .ok_or("the selected Scottland session has no launcher PID")?
            .to_owned();
        let directory = env::var_os("SCOTTLAND_SESSION_DIR")
            .filter(|path| !path.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(scottland::dirs::runtime_dir);
        Ok(Self {
            path: directory.join(format!("{}.media-source", session.name)),
            session_pid,
        })
    }

    fn read(&self) -> Result<Option<String>, String> {
        match fs::read_to_string(&self.path) {
            Ok(data) => Ok(data
                .split_once('\n')
                .filter(|(pid, _)| *pid == self.session_pid)
                .map(|(_, name)| name.to_owned())),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
            Err(error) => Err(format!("could not read media selection: {error}")),
        }
    }

    fn select(&self, name: &str) -> Result<(), String> {
        fs::write(&self.path, format!("{}\n{name}", self.session_pid))
            .map_err(|error| format!("could not save media selection: {error}"))
    }

    fn clear(&self) -> Result<(), String> {
        match fs::remove_file(&self.path) {
            Ok(()) => Ok(()),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(error) => Err(format!("could not clear media selection: {error}")),
        }
    }
}

pub fn run(command: &str, direction: &str) -> Result<(), String> {
    let session = session::current(None).map_err(|error| error.to_string())?;
    let selection = Selection::for_session(&session)?;
    let address = session
        .var("DBUS_SESSION_BUS_ADDRESS")
        .and_then(|address| address.to_str())
        .ok_or("the selected Scottland session has no D-Bus address")?;
    let connection = Builder::address(address)
        .and_then(|builder| builder.method_timeout(CONFIRMATION).build())
        .map_err(|error| format!("cannot connect to the session bus: {error}"))?;
    let mut players = players(&connection)?;
    let selected = selection.read()?;
    let selected_index = selected
        .as_deref()
        .and_then(|selected| players.iter().position(|player| player.name == selected));
    if selected.is_some() && selected_index.is_none() {
        selection.clear()?;
    }
    if players.is_empty() {
        return Err("there is no media player".into());
    }

    let active = selected_index
        .or_else(|| players.iter().position(|player| player.status == "Playing"))
        .unwrap_or(0);
    if command == "media" {
        let player = &mut players[active];
        return match direction {
            "next" => player.request("Next"),
            "previous" => player.request("Previous"),
            "play-pause" if player.status == "Playing" => player.confirm("Pause", "Paused"),
            "play-pause" => player.confirm("Play", "Playing"),
            _ => unreachable!("the audio command validates media actions"),
        };
    }

    let target = if direction == "next" {
        (active + 1) % players.len()
    } else {
        (active + players.len() - 1) % players.len()
    };
    let playing: Vec<_> = players
        .iter()
        .enumerate()
        .filter(|(index, player)| *index != target && player.status == "Playing")
        .map(|(index, _)| index)
        .collect();
    if !playing.is_empty() {
        transfer(&mut players, target, &playing, &selection)?;
    } else {
        selection.select(&players[target].name)?;
    }
    let name = players[target].name.as_str();
    let identity = Proxy::new(&connection, name, PATH, ROOT)
        .and_then(|proxy| proxy.get_property::<String>("Identity"))
        .ok()
        .filter(|identity| !identity.is_empty());
    println!("{}", identity.as_deref().unwrap_or(&name[PREFIX.len()..]));
    Ok(())
}

fn players(connection: &Connection) -> Result<Vec<Player<'_>>, String> {
    let bus = DBusProxy::new(connection)
        .map_err(|error| format!("cannot address the session bus: {error}"))?;
    let names = bus
        .list_names()
        .map_err(|error| format!("cannot list session bus names: {error}"))?;
    let mut names: Vec<_> = names
        .iter()
        .map(ToString::to_string)
        .filter(|name| name.starts_with(PREFIX))
        .collect();
    names.sort();
    let mut players = Vec::new();
    for name in names {
        let proxy: Proxy<'_> = zbus::blocking::proxy::Builder::new(connection)
            .destination(name.clone())
            .and_then(|builder| builder.path(PATH))
            .and_then(|builder| builder.interface(PLAYER))
            .and_then(|builder| builder.cache_properties(CacheProperties::No).build())
            .map_err(|error| format!("cannot address {name}: {error}"))?;
        let mut player = Player {
            name,
            proxy,
            status: String::new(),
        };
        if let Err(error) = player.read_status() {
            // D-Bus ownership can change between listing and reading a player.
            // Continuing with an unknown playback status could interrupt the wrong player.
            return Err(format!(
                "cannot read {} playback status: {error}",
                player.name
            ));
        }
        players.push(player);
    }
    Ok(players)
}

fn transfer(
    players: &mut [Player<'_>],
    target: usize,
    playing: &[usize],
    selection: &Selection,
) -> Result<(), String> {
    if let Err(error) = players[target].confirm("Play", "Playing") {
        let mut errors = vec![error];
        for &index in playing {
            let player = &mut players[index];
            if player.read_status().is_ok() && player.status != "Playing" {
                if let Err(error) = player.confirm("Play", "Playing") {
                    errors.push(error);
                }
            }
        }
        return Err(transfer_error(errors, players, target, playing));
    }

    let mut errors = Vec::new();
    for &index in playing {
        if let Err(error) = players[index].confirm("Pause", "Paused") {
            errors.push(error);
            break;
        }
    }
    if let Err(error) = selection.select(&players[target].name) {
        errors.push(error);
    }
    if errors.is_empty() {
        Ok(())
    } else {
        Err(transfer_error(errors, players, target, playing))
    }
}

fn transfer_error(
    errors: Vec<String>,
    players: &mut [Player<'_>],
    target: usize,
    playing: &[usize],
) -> String {
    let mut report = errors.join("\n");
    for index in std::iter::once(target).chain(playing.iter().copied()) {
        let player = &mut players[index];
        let _ = player.read_status();
        report.push_str(&format!(
            "\n{} last reported {}",
            player.name, player.status
        ));
    }
    report
}
