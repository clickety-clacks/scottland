use std::collections::HashMap;

pub fn displays<'a>(rows: impl Iterator<Item = (&'a str, &'a [u8])>) -> Vec<String> {
    let mut labels: Vec<_> = rows
        .map(|(mime, data)| {
            if mime.starts_with("image/") {
                image_size(data, mime).map_or_else(
                    || "Image".to_owned(),
                    |(width, height)| format!("Image {width}×{height}"),
                )
            } else {
                display_text(data)
            }
        })
        .collect();
    let mut counts = HashMap::new();
    for label in &labels {
        *counts.entry(label.clone()).or_insert(0) += 1;
    }
    let marker = (0..)
        .map(|index| format!(" · entry-{index}:"))
        .find(|marker| labels.iter().all(|label| !label.contains(marker)))
        .expect("there are finitely many labels");
    let mut ordinals = HashMap::new();
    for label in &mut labels {
        if counts[label] > 1 {
            let ordinal = ordinals.entry(label.clone()).or_insert(0);
            *ordinal += 1;
            label.push_str(&format!("{marker}{ordinal}"));
        }
    }
    labels
}

fn display_text(data: &[u8]) -> String {
    let text = String::from_utf8_lossy(data);
    let first_break = text.find(['\n', '\r']);
    let first = &text[..first_break.unwrap_or(text.len())];
    let mut label = if first.chars().count() > 96 {
        let mut abbreviated: String = first.chars().take(95).collect();
        abbreviated.push('…');
        abbreviated
    } else {
        first.to_owned()
    };
    if first_break.is_some() {
        label.push_str(" ↵…");
    }
    label
}

fn bytes<const N: usize>(data: &[u8], offset: usize) -> Option<[u8; N]> {
    data.get(offset..offset.checked_add(N)?)?.try_into().ok()
}

fn image_size(data: &[u8], mime: &str) -> Option<(u32, u32)> {
    match mime {
        "image/png" if data.starts_with(b"\x89PNG\r\n\x1a\n") => Some((
            u32::from_be_bytes(bytes(data, 16)?),
            u32::from_be_bytes(bytes(data, 20)?),
        )),
        "image/gif" if data.starts_with(b"GIF") => Some((
            u16::from_le_bytes(bytes(data, 6)?).into(),
            u16::from_le_bytes(bytes(data, 8)?).into(),
        )),
        "image/bmp" if data.starts_with(b"BM") => Some((
            i32::from_le_bytes(bytes(data, 18)?).unsigned_abs(),
            i32::from_le_bytes(bytes(data, 22)?).unsigned_abs(),
        )),
        "image/webp"
            if data.starts_with(b"RIFF") && data.get(8..12)? == b"WEBP" && data.len() >= 30 =>
        {
            match data.get(12..16)? {
                b"VP8X" => {
                    let read = |offset| {
                        let [a, b, c] = bytes(data, offset)?;
                        Some(1 + u32::from_le_bytes([a, b, c, 0]))
                    };
                    Some((read(24)?, read(27)?))
                }
                b"VP8 " => Some((
                    (u16::from_le_bytes(bytes(data, 26)?) & 0x3fff).into(),
                    (u16::from_le_bytes(bytes(data, 28)?) & 0x3fff).into(),
                )),
                b"VP8L" => {
                    let bits = u32::from_le_bytes(bytes(data, 21)?);
                    Some(((bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1))
                }
                _ => None,
            }
        }
        "image/jpeg" if data.starts_with(b"\xff\xd8") => jpeg_size(data),
        "image/tiff" | "image/x-tiff" => tiff_size(data),
        _ => None,
    }
}

fn jpeg_size(data: &[u8]) -> Option<(u32, u32)> {
    let mut offset = 2;
    while offset + 4 <= data.len() {
        if data[offset] != 0xff {
            offset += 1;
            continue;
        }
        let marker = data[offset + 1];
        offset += 2;
        if matches!(marker, 0xd0..=0xd9) {
            continue;
        }
        let length = u16::from_be_bytes(bytes(data, offset)?) as usize;
        if length < 2 || offset + length > data.len() {
            return None;
        }
        if matches!(marker, 0xc0..=0xc3 | 0xc5..=0xc7 | 0xc9..=0xcb | 0xcd..=0xcf) {
            let height = u16::from_be_bytes(bytes(data, offset + 3)?);
            let width = u16::from_be_bytes(bytes(data, offset + 5)?);
            return Some((width.into(), height.into()));
        }
        offset += length;
    }
    None
}

fn tiff_size(data: &[u8]) -> Option<(u32, u32)> {
    let little = match data.get(..2)? {
        b"II" => true,
        b"MM" => false,
        _ => return None,
    };
    let short = |offset| {
        let value = bytes(data, offset)?;
        Some(if little {
            u16::from_le_bytes(value)
        } else {
            u16::from_be_bytes(value)
        })
    };
    let long = |offset| {
        let value = bytes(data, offset)?;
        Some(if little {
            u32::from_le_bytes(value)
        } else {
            u32::from_be_bytes(value)
        })
    };
    if short(2)? != 42 {
        return None;
    }
    let directory = long(4)? as usize;
    let count = short(directory)? as usize;
    let mut width = 0;
    let mut height = 0;
    for index in 0..count {
        let entry = directory.checked_add(2 + index * 12)?;
        let tag = short(entry)?;
        let kind = short(entry + 2)?;
        let values = long(entry + 4)?;
        if !matches!(tag, 256 | 257) || values == 0 {
            continue;
        }
        let mut value_offset = entry + 8;
        if values > 1 {
            value_offset = long(value_offset)? as usize;
        }
        let dimension = match kind {
            3 => short(value_offset)?.into(),
            4 => long(value_offset)?,
            _ => continue,
        };
        if tag == 256 {
            width = dimension;
        } else {
            height = dimension;
        }
    }
    (width > 0 && height > 0).then_some((width, height))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn text_is_single_line_and_clips_at_the_previous_limit() {
        assert_eq!(display_text(b"alpha\nbeta"), "alpha ↵…");
        assert_eq!(display_text(&[b'x'; 97]), format!("{}…", "x".repeat(95)));
    }

    #[test]
    fn png_preview_reports_header_dimensions() {
        let mut png = b"\x89PNG\r\n\x1a\n".to_vec();
        png.extend([0; 8]);
        png.extend(640u32.to_be_bytes());
        png.extend(480u32.to_be_bytes());
        assert_eq!(
            displays([("image/png", png.as_slice())].into_iter()),
            ["Image 640×480"]
        );
    }

    #[test]
    fn duplicates_do_not_collide_with_literal_markers() {
        let rows = [
            ("text/plain", b"same".as_slice()),
            ("text/plain", b"same"),
            ("text/plain", b"same \xc2\xb7 entry-0:1"),
        ];
        assert_eq!(
            displays(rows.into_iter()),
            ["same · entry-1:1", "same · entry-1:2", "same · entry-0:1"]
        );
    }
}
