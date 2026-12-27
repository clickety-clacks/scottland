# Attention

How a window says it needs the user, and how Scottland shows it. Showing it is in
[widgets.md](widgets.md) (WG15) and [../core/INVARIANTS.md](../core/INVARIANTS.md) (L28). This doc
records the product owner's design request (2026-10-01): attention from anywhere, many sources at once,
plugged in by configuration, never by code that names a particular app. Rows say what's built.

## What exists now

- Built-in sources: an app asking for focus (xdg-activation: a terminal's bell, a finished task),
  the urgency hint, a desktop notification from the process that owns the window.
- Configured sources: `attention.d/<name>.ini` files (the user's in ~/.config/scottland/attention.d/),
  each naming a command that lists the windows needing attention, how its entries name windows,
  how often to read it (or a file to watch), and a command to run when the user answers one.
  `scottland-attention-sources` runs them; a reload picks up new or changed ones. See the
  Scottland skill for the format. Any process can also call IPC `scottland/attention {window,
  attention, source}` directly.
- Shown as a breathing halo in the selected attention color: the palette's color, warm red/amber,
  or cool yellow/green. The Goo tab choice applies live to window and widget Goo or fallback halos;
  cleared when the user goes to it. A collapsed widget also peeks expanded for five seconds
  on each raised request (WG19); renewed requests restart the interval. Expiry changes only
  presentation, leaving the attention sources intact.
- Verified headless: a Ghostty bell (its default `bell-features` include `attention`) reaches a
  widgetized Ghostty window's halo with no Agentd involved. Agents running over mosh only ring it
  if they ring the terminal's bell (Claude Code: `preferredNotifChannel` set to `terminal_bell`).

## Local attention daemon (N2)

`attentiond` is Scottland core's sender-neutral local service. It accepts newline-delimited JSON on
`$XDG_RUNTIME_DIR/attention/attention.sock`, stores messages under `$XDG_STATE_HOME/attention/`,
and reflects local deliveries without a network or sender registry. Its bound wire contract is
attention-local-v0 revision 4; the Scottland window client and Agentd bridge are separate work.

| ID | Invariant | Status |
|---|---|---|
| AD-1 | The private per-user runtime directory contains the sole v0 intake: `attention.sock`. | implemented |
| AD-2 | One daemon owns the socket; a live instance is left untouched and a stale socket is replaced. | implemented |
| AD-3 | The package enables a user service from `default.target`, independent of the Scottland session. | implemented |
| AD-4 | The daemon opens no network connections; local delivery uses one seam. | implemented |
| AD-5 | Sender ids are opaque values; the daemon reads no sender registry or product-specific state. | implemented |
| AD-6 | Global ids deduplicate open and closed messages; the first payload and lifecycle win. | implemented |
| AD-7 | Each new message reaches every subscribed client as `message`, and every other client as `knock`. | implemented |
| AD-8 | Replacing a subscription returns an acceptance-ordered snapshot of all open messages before later pushes. | implemented |
| AD-9 | A valid lifecycle closes an open message once and is pushed to all clients. | implemented |
| AD-10 | Answers close and persist the message, reach open connections that posted for its sender, and never invoke callbacks. | implemented |
| AD-11 | Open and closed records survive daemon restart in the XDG state directory. | implemented |
| AD-12 | Open-message and closed-record counts are bounded; closed records age from last touch and `by_when` does not expire them. | implemented |

## Invariants (direction)

| ID | Invariant | Status |
|---|---|---|
| AT1 | Any process can turn a window's attention on or off, under its own source name, through a documented interface (CLI and D-Bus), without polling: sources push. | partly (IPC `scottland/attention` with a source name; no CLI or D-Bus yet) |
| AT2 | A window can have attention from several sources at once; each source turns only its own off; the halo shows while any source has it on. Going to the window answers all of them (and each configured source's `answered` command runs). | implemented (headless) |
| AT3 | Sources plug in by configuration: Scottland's built-ins plus configured ones (attention.d), including ones fed over the network, e.g. a watcher subscribed to an agent hub's event stream that maps agents to their terminal windows. No Scottland code names a particular app. | partly (list-command sources, polled or file-watched; push sources not yet) |
| AT4 | Per-app configuration, by the user or the user's agent: which sources count for an app (default when none is set: the built-ins, so a bell works out of the box), in a config file documented in the Scottland skill. | not built |
| AT5 | Sources address windows by what they know: a window id, a process (and its children), an app-id, a title, or richer identity (a terminal pane, an SSH/mosh host and session, an agent id), resolved to windows by Scottland. | not built |
| AT6 | Showing attention is separate from detecting it: the halo (window or widget), and later anything else (a list, a sound), read one plugin-owned attention source set in the desktop model. Subscribers receive complete versioned attention slices, including the current state immediately; configured sources read their marked state from that snapshot, never from a mirrored `marked` map, model polling or a reload drift check. Attention action replies also carry a full current slice; source listings resolve PIDs from that slice. See [desktop-model.md](desktop-model.md), DM1-DM3, DM5. | implemented (headless; halo and collapsed-widget peek) |

## Notes

- An agent-hub watcher fits AT3 as one source among others: a hub that pushes agent state as
  Server-Sent Events can be subscribed to, each agent resolved to its terminal window, and
  attention turned on and off, with no polling. That needs push sources (a long-running command
  writing on/off lines), the next step for AT3.
- A user's attention-app list can be a configured source in that user's own
  ~/.config/scottland/attention.d/ (personal configuration, not Scottland code).

Action replies are validated before replacing a snapshot. Stale listed IDs are ignored; a
window closing during marking or removal leaves the helper running for other sources/windows.
`tests/state-regressions-test.py` closes a listed window, then checks that the running helper can mark another window.
- Notifications: Scottland will redefine how notifications are shown and how they work (product owner,
  2026-10-01), as part of attention: the desktop's own notification surfaces and behavior replace the
  integration's where they conflict (C5). Not designed yet.
