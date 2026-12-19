//! Wire format used by the session clipboard service.

use std::env;
use std::io::{self, Read, Write};
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::time::Duration;

pub enum Operation {
    List = 2,
    Clear = 3,
    CopyText = 4,
    CopyFile = 5,
    Select = 6,
    Snapshot = 7,
    Release = 8,
    TypeText = 9,
    TempFile = 10,
}

pub fn call(operation: Operation, payload: &[u8]) -> Result<Vec<u8>, String> {
    let display = env::var_os("WAYLAND_DISPLAY")
        .as_deref()
        .and_then(|display| Path::new(display).file_name())
        .filter(|display| !display.is_empty())
        .map_or_else(
            || "wayland-0".into(),
            |display| display.to_string_lossy().into_owned(),
        );
    let runtime = env::var_os("XDG_RUNTIME_DIR")
        .filter(|path| !path.is_empty())
        .ok_or("XDG_RUNTIME_DIR is unavailable")?;
    let socket = Path::new(&runtime)
        .join("scottland")
        .join(format!("clipboard-{display}"))
        .join("service.sock");
    exchange(&socket, operation, payload).map_err(|error| error.to_string())
}

fn exchange(socket: &Path, operation: Operation, payload: &[u8]) -> io::Result<Vec<u8>> {
    let mut stream = UnixStream::connect(socket)?;
    let timeout = Some(Duration::from_secs(15));
    stream.set_read_timeout(timeout)?;
    stream.set_write_timeout(timeout)?;
    let length = u32::try_from(payload.len() + 1).map_err(|_| {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "clipboard payload is too large",
        )
    })?;
    stream.write_all(&length.to_be_bytes())?;
    stream.write_all(&[operation as u8])?;
    stream.write_all(payload)?;
    let mut header = [0; 4];
    stream.read_exact(&mut header)?;
    let length = u32::from_be_bytes(header) as usize;
    if length == 0 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "the clipboard service returned an empty response",
        ));
    }
    let mut status = [0];
    stream.read_exact(&mut status)?;
    let mut body = Vec::new();
    let read = stream.take((length - 1) as u64).read_to_end(&mut body)?;
    if read != length - 1 {
        return Err(io::Error::new(
            io::ErrorKind::UnexpectedEof,
            "the clipboard service closed its connection",
        ));
    }
    if status[0] != 0 {
        let detail = String::from_utf8_lossy(&body);
        let message = detail
            .lines()
            .next()
            .filter(|line| !line.is_empty())
            .unwrap_or("clipboard operation failed");
        return Err(io::Error::other(message.to_owned()));
    }
    Ok(body)
}

pub fn put_field(payload: &mut Vec<u8>, value: &[u8]) -> Result<(), String> {
    let length = u32::try_from(value.len()).map_err(|_| "clipboard field is too large")?;
    payload.extend(length.to_be_bytes());
    payload.extend(value);
    Ok(())
}

pub struct Reader<'a>(&'a [u8]);

impl<'a> Reader<'a> {
    pub fn new(data: &'a [u8]) -> Self {
        Self(data)
    }

    fn take(&mut self, length: usize) -> Result<&'a [u8], String> {
        let (part, rest) = self
            .0
            .split_at_checked(length)
            .ok_or("the clipboard service returned malformed data")?;
        self.0 = rest;
        Ok(part)
    }

    pub fn u32(&mut self) -> Result<u32, String> {
        Ok(u32::from_be_bytes(
            self.take(4)?.try_into().expect("four bytes"),
        ))
    }

    pub fn u64(&mut self) -> Result<u64, String> {
        Ok(u64::from_be_bytes(
            self.take(8)?.try_into().expect("eight bytes"),
        ))
    }

    pub fn field(&mut self) -> Result<&'a [u8], String> {
        let length = self.u32()? as usize;
        self.take(length)
    }

    pub fn finish(self) -> Result<(), String> {
        if self.0.is_empty() {
            Ok(())
        } else {
            Err("the clipboard service returned malformed data".into())
        }
    }
}
