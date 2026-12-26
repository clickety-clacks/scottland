//! What a pick does with each pointer and key event (CP1, CP2), apart from any drawing.
//!
//! The overlay reports events in global logical coordinates and draws what this module answers:
//! a highlight, a notice, or the end of the pick. Window rectangles come only from a window
//! listing that says which output draws each window; without one, the paths that need them say
//! so and every other path still works. Without Wayfire's IPC there are no windows, but a click on
//! a point inside exactly one output's rectangle still picks that output.

use scottland::capture::{Point, Rect, ordered_unique_window_rectangles, smallest_containing};

/// A drag covering less than this many square logical pixels counts as a click in `smart`.
const SMART_CLICK_AREA: u128 = 20;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Mode {
    Smart,
    Region,
    Windows,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Key {
    Tab,
    CtrlTab,
    Left,
    Right,
    Up,
    Down,
    Return,
    CtrlReturn,
    Escape,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Reply {
    /// Highlight this rectangle, or nothing.
    Highlight(Option<Rect>),
    /// Tell the user something and keep picking.
    Notice(String),
    /// The pick ended with this rectangle.
    Picked(Rect),
    /// The user cancelled.
    Cancelled,
    /// Nothing changes.
    Nothing,
}

/// What is highlighted: a window rectangle, or the focused output where no smaller window is.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Target {
    Window(Rect),
    Output(Rect),
}

impl Target {
    fn rect(self) -> Rect {
        match self {
            Target::Window(rect) | Target::Output(rect) => rect,
        }
    }
}

pub struct Picker {
    mode: Mode,
    /// The focused output; `None` when the session cannot say which output has focus.
    focused: Option<Rect>,
    /// Window rectangles on the focused output, unique, in CP1 order; `None` when the window
    /// listing cannot say which output draws each window.
    windows: Option<Vec<Rect>>,
    /// Why `windows` is `None`.
    unavailable: String,
    /// Output rectangles a click picks from when there are no windows because Wayfire's IPC is
    /// unavailable; empty otherwise.
    outputs: Vec<Rect>,
    pointer: Option<Point>,
    /// The window rectangle keys move from.
    current: Option<Rect>,
    highlight: Option<Target>,
}

impl Picker {
    pub fn new(mode: Mode, focused: Option<Rect>, windows: Result<Vec<Rect>, String>) -> Self {
        let (windows, unavailable) = match windows {
            Ok(windows) => (
                Some(ordered_unique_window_rectangles(&windows)),
                String::new(),
            ),
            Err(reason) => (None, reason),
        };
        Self {
            mode,
            focused,
            windows,
            unavailable,
            outputs: Vec::new(),
            pointer: None,
            current: None,
            highlight: None,
        }
    }

    /// Without windows, let a click pick the output whose rectangle alone contains it.
    pub fn with_output_clicks(mut self, outputs: Vec<Rect>) -> Self {
        self.outputs = outputs;
        self
    }

    pub fn hover(&mut self, point: Point) -> Reply {
        self.pointer = Some(point);
        if self.mode == Mode::Region {
            return Reply::Nothing;
        }
        let Some(windows) = &self.windows else {
            let output = self.output_at(point).ok().map(Target::Output);
            return self.set_highlight(output);
        };
        let window = smallest_containing(point, windows);
        self.current = window;
        let target = self.target(point, window);
        self.set_highlight(target)
    }

    /// The pointer went down at `from` and is now at `to`, still down: highlight what releasing
    /// here would pick by a click. A `smart` drag big enough to pick its own rectangle shows only
    /// the dragged box.
    pub fn drag(&mut self, from: Point, to: Point) -> Reply {
        match self.mode {
            Mode::Region => Reply::Nothing,
            Mode::Windows => self.hover(to),
            Mode::Smart => {
                let dragged = drag_rect(from, to);
                let reply = if area(dragged) >= SMART_CLICK_AREA {
                    self.set_highlight(None)
                } else {
                    self.hover(Point {
                        x: dragged.x,
                        y: dragged.y,
                    })
                };
                self.pointer = Some(to);
                reply
            }
        }
    }

    /// The pointer went down at `from` and came up at `to`.
    pub fn release(&mut self, from: Point, to: Point) -> Reply {
        let dragged = drag_rect(from, to);
        match self.mode {
            Mode::Region if dragged.width == 0 || dragged.height == 0 => Reply::Nothing,
            Mode::Region => Reply::Picked(dragged),
            Mode::Windows => self.click(to),
            Mode::Smart if area(dragged) >= SMART_CLICK_AREA => Reply::Picked(dragged),
            Mode::Smart => {
                let point = Point {
                    x: dragged.x,
                    y: dragged.y,
                };
                match self.focused {
                    // A click outside the focused output picks the dragged rectangle itself.
                    Some(focused) if !focused.contains(point) => Reply::Picked(dragged),
                    _ => self.click(point),
                }
            }
        }
    }

    pub fn key(&mut self, key: Key) -> Reply {
        if key == Key::Escape {
            return Reply::Cancelled;
        }
        if self.mode == Mode::Region {
            return Reply::Nothing;
        }
        if key == Key::CtrlReturn {
            return match self.focused {
                Some(focused) => Reply::Picked(focused),
                None => Reply::Notice(format!(
                    "Which screen has focus is unknown: {}. {}",
                    self.unavailable,
                    self.instead()
                )),
            };
        }
        if key == Key::Return {
            // Return picks a highlighted window rectangle only; the output is Ctrl+Return's.
            return match self.highlight {
                Some(Target::Window(rect)) => Reply::Picked(rect),
                _ => Reply::Nothing,
            };
        }
        let Some(windows) = &self.windows else {
            return Reply::Notice(self.unavailable_notice());
        };
        if windows.is_empty() {
            return Reply::Nothing;
        }
        let next = match key {
            Key::Tab | Key::CtrlTab => step(windows, self.current, key == Key::Tab),
            _ => {
                let from = match (self.current, self.pointer) {
                    (Some(rect), _) => center(rect),
                    (None, Some(point)) => point,
                    (None, None) => match self.focused {
                        Some(focused) => center(focused),
                        None => return Reply::Nothing,
                    },
                };
                nearest(windows, self.current, from, key)
            }
        };
        match next {
            Some(rect) => {
                self.current = Some(rect);
                self.set_highlight(Some(Target::Window(rect)))
            }
            None => Reply::Nothing,
        }
    }

    /// A click at `point` in `windows` mode, or a small drag in `smart`.
    fn click(&mut self, point: Point) -> Reply {
        if self.focused.is_some_and(|focused| !focused.contains(point)) {
            return Reply::Nothing;
        }
        let Some(windows) = &self.windows else {
            if self.outputs.is_empty() {
                return Reply::Notice(self.unavailable_notice());
            }
            return match self.output_at(point) {
                Ok(output) => Reply::Picked(output),
                Err(0) => Reply::Notice("That point is on no screen. Drag a region.".to_string()),
                Err(_) => Reply::Notice(
                    "That point is on more than one screen, so which one to capture is unknown. Drag a region."
                        .to_string(),
                ),
            };
        };
        let window = smallest_containing(point, windows);
        match self.target(point, window) {
            Some(target) => Reply::Picked(target.rect()),
            None => Reply::Nothing,
        }
    }

    /// What a `windows` click at `point` picks, given the smallest window rectangle containing
    /// it: that window, or the focused output when it is no smaller (the output first on equal
    /// areas) or there is none.
    fn target(&self, point: Point, window: Option<Rect>) -> Option<Target> {
        let focused = self.focused.filter(|focused| focused.contains(point))?;
        match window {
            Some(window) if area(window) < area(focused) => Some(Target::Window(window)),
            _ => Some(Target::Output(focused)),
        }
    }

    /// The one output rectangle among `outputs` that contains `point`, or `Err(0)` when none
    /// does and `Err(2)` when more than one does. Runs on every pointer move, so it stops at the
    /// second match and allocates nothing.
    fn output_at(&self, point: Point) -> Result<Rect, usize> {
        let mut containing = self.outputs.iter().filter(|output| output.contains(point));
        match (containing.next(), containing.next()) {
            (Some(only), None) => Ok(*only),
            (None, _) => Err(0),
            (Some(_), Some(_)) => Err(2),
        }
    }

    fn set_highlight(&mut self, highlight: Option<Target>) -> Reply {
        if self.highlight == highlight {
            return Reply::Nothing;
        }
        self.highlight = highlight;
        Reply::Highlight(highlight.map(Target::rect))
    }

    fn unavailable_notice(&self) -> String {
        format!(
            "Window picking is unavailable: {}. {}",
            self.unavailable,
            self.instead()
        )
    }

    /// What still picks when windows or focus are unknown.
    fn instead(&self) -> &'static str {
        match (self.outputs.is_empty(), self.focused.is_some()) {
            (true, true) => "Drag a region, or press Ctrl+Return for the whole screen.",
            (true, false) => "Drag a region.",
            (false, true) => {
                "Click the screen or press Ctrl+Return to capture it, or drag a region."
            }
            (false, false) => "Click a screen to capture it, or drag a region.",
        }
    }
}

pub fn geometry(rect: Rect) -> String {
    format!("{},{} {}x{}", rect.x, rect.y, rect.width, rect.height)
}

fn area(rect: Rect) -> u128 {
    u128::from(rect.width) * u128::from(rect.height)
}

fn drag_rect(from: Point, to: Point) -> Rect {
    Rect {
        x: from.x.min(to.x),
        y: from.y.min(to.y),
        width: from.x.abs_diff(to.x),
        height: from.y.abs_diff(to.y),
    }
}

fn center(rect: Rect) -> Point {
    Point {
        x: rect.x + (rect.width / 2) as i64,
        y: rect.y + (rect.height / 2) as i64,
    }
}

/// The next (or previous) window rectangle in reading order: top edge, then left edge.
fn step(windows: &[Rect], current: Option<Rect>, forward: bool) -> Option<Rect> {
    let mut ordered = windows.to_vec();
    ordered.sort_by(|a, b| {
        (a.y, a.x)
            .cmp(&(b.y, b.x))
            .then_with(|| geometry(*a).cmp(&geometry(*b)))
    });
    let at = current.and_then(|rect| ordered.iter().position(|other| *other == rect));
    let index = match (at, forward) {
        (None, true) => 0,
        (None, false) => ordered.len() - 1,
        (Some(index), true) => (index + 1) % ordered.len(),
        (Some(index), false) => (index + ordered.len() - 1) % ordered.len(),
    };
    ordered.get(index).copied()
}

/// The window rectangle nearest `from` in the arrow's direction, by the distance along the arrow
/// plus twice the distance across it; the current one is never its own neighbour.
fn nearest(windows: &[Rect], current: Option<Rect>, from: Point, key: Key) -> Option<Rect> {
    let mut best: Option<(Rect, i128)> = None;
    for rect in windows {
        if Some(*rect) == current {
            continue;
        }
        let to = center(*rect);
        let dx = i128::from(to.x) - i128::from(from.x);
        let dy = i128::from(to.y) - i128::from(from.y);
        let (along, across) = match key {
            Key::Left => (-dx, dy),
            Key::Right => (dx, dy),
            Key::Up => (-dy, dx),
            Key::Down => (dy, dx),
            _ => return None,
        };
        if along <= 0 {
            continue;
        }
        let score = along + 2 * across.abs();
        if best.is_none_or(|(_, best_score)| score < best_score) {
            best = Some((*rect, score));
        }
    }
    best.map(|(rect, _)| rect)
}
