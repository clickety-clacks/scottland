# Notes for a Scottland distro

Scottland is a desktop (a window manager on Wayfire) that installs on top of a distro (Omarchy, Ubuntu).
See the [Omarchy install guide](../README.md#install-and-upgrade-on-omarchy).
A Scottland distro is a separate project: installer, package choices, default
configuration, update channel. It would depend on Scottland the way Omarchy depends on Hyprland.

These are defaults that belong to such a distro rather than to Scottland's core, collected as they
come up, so the decision isn't lost while there is nowhere better to put them.

## Name

**Gooarchy**, pronounced "goo-ah-shee" (product owner, 2026-10-03): goo, Arch and anarchy, after Omarchy, which
DHH pronounces "om-ah-shee". The name was checked for collisions on 2026-10-03: no project or product
by that name, GitHub name and the .com/.org domains unregistered. gooarchy.com registered on Porkbun
2026-10-03 (the user's account, WHOIS privacy on). Public repository:
[clickety-clacks/gooarchy](https://github.com/clickety-clacks/gooarchy).

## Gooarchy flavorings (product owner, 2026-10-03)

Gooarchy flavorings (which app widgets ship and whose, e.g. The user's Ghostty widget rather than someone
else's, and the app defaults listed below) lives in its own package,
[clickety-clacks/gooarchy-flavorings](https://github.com/clickety-clacks/gooarchy-flavorings), not in
Scottland's core (which defines what a widget is, never which ones ship) and not in the distro alone.
Both the Gooarchy distro and Scottland's Omarchy adapter install it: Omarchy has no widget concept, so
without it Scottland on Omarchy is incomplete. On Omarchy, flavorings add what Omarchy doesn't define
(widgets); they override an Omarchy choice only where that gives a better core Gooarchy experience than Omarchy's binding, and every override is reported to the user with its reason (adapter O20/O21). App tuning stays additive (C7).
Each app widget is its own component built on Scottland's public widget interface (WG1-WG23), which
therefore has to stay stable enough for outside packages.

## Starting clean (product owner, 2026-10-04)

Gooarchy is patterned after Omarchy (installer structure, packaging, updates) but starts clean on plain Arch: it does not carry Omarchy's shell or the Hyprland shim. What Gooarchy lacks stays visibly missing (no bar yet means no bar) so the deficit is defined by the built distro, not hidden by borrowed parts.

## No bar and no notification daemon for now (product owner, 2026-10-04)

Gooarchy will have its own bar and its own notification system (see docs/knocks.md for the direction). Until they exist it ships neither: no borrowed bar, no stock notification daemon. Known consequences to list in the deficit: no clock/battery/network/volume indicators or tray; desktop notifications from apps are dropped (attention from bells and Scottland's own sources still works); volume/brightness keys work without an on-screen indicator; full-screen do-not-disturb hooks have nothing to hold.

## Defaults to ship

- **Strata ([lgse/strata](https://github.com/lgse/strata)) is Gooarchy's standard file browser** (product owner, 2026-10-04): installed by default and set as the file manager (folder handler, Super+Shift+F). It ships in gooarchy-flavorings.
- **Terminal window titles read "session on host"** (product owner, 2026-10-01), the same on every machine:
  tmux `set -g set-titles on` and `set -g set-titles-string '#S on #h'`, and no `[mosh] ` prefix
  (mosh honors `MOSH_TITLE_NOPREFIX=1` in the client's environment). The window title is what a
  widget's card shows first (WG10), so it should say what's in the window and where.
- **agentd ([clickety-clacks/agentd](https://github.com/clickety-clacks/agentd)) as an attention
  source**: the distro installs agentd and wires it into Scottland's attention as a configured source
  (docs/attention.md: AT3, a source fed over the network, and AT5, resolving an agent to its terminal
  window), so an agent that needs the user lights up its window or widget wherever the agent runs.
- **Coding agents ring the terminal's bell when they need the user**, so Scottland's attention
  (WG15, docs/attention.md) sees them, including over mosh where desktop notifications from the
  remote host can't arrive (Claude Code: `preferredNotifChannel: terminal_bell`).
- **Touchpad tapping and tap-and-drag on**: double-tap-and-drag with drag lock (L22) and the three-finger click-drag window resize (L24) ride on
  libinput's tap-and-drag.
- **A notification daemon with a do-not-disturb control, and a `focus.d` hook for it**, so full screen
  holds notifications (FS1, tenet 6). On Omarchy the adapter provides this.
- **Which terminal Super+Enter opens** (`command_terminal`, today `ghostty` in core's shipped config).
- **Linking Scottland's agent skill into the coding agents a user runs** (today core's
  autostart.d/02-link-agent-skills picks Claude Code, Codex, pi, Hermes).
- **The opinionated keybindings** in core's shipped config that follow Omarchy's choices.

- **Chromium uses the system title bar and borders** (product owner, 2026-10-03): ship Chromium with
  "Use system title bar and borders" on (profile preference `browser.custom_chrome_frame = false`),
  so it doesn't draw its own frame with transparent margins inside its window geometry; goo and the
  halo then sit against its edge. Scottland itself should still handle client-drawn frames
  generically for users who change it.
- **Cross-app theming engine and day/night themes**: a Scottland distro chooses and runs a
  cross-app theme engine (Omarchy’s, an equivalent, or Aether) and its default named day/night
  themes. Scottland core follows the active light/dark preference and palette; its optional
  `scottland-sunlight` package schedules actual sunrise/sunset transitions and requests only a mode.
  The Omarchy adapter consumes each transition once and applies its selected day/night theme only
  at that boundary.
  Intended direction: a desktop-agnostic palette engine, its own repository that the distro installs,
  driven by per-desktop schemas of semantic colors (attention first); the distro ships the default
  themes and Scottland reads configs made with the Scottland schema. See
  [palette-engine.md](palette-engine.md) (concept, not started).

## Not distro material

App-compatibility knowledge that every Scottland install needs stays in Scottland's shipped config
(for example, which apps take touchscreen scrolling as wheel steps), and the Omarchy adapter stays an
integration package (it could become its own repository).

## Kernel (product owner, 2026-10-05)

Gooarchy builds its own kernel from Omarchy's linux-omarchy patch set, tracking Omarchy's
releases, plus Gooarchy's own fixes on top (first: Cirrus Logic's spi-cs42l43 speaker-ID
workaround, which fixes silent speakers on the Dell XPS 13 DX13260). It becomes the default once
it passes the VM test and real hardware. Gooarchy does not depend on Omarchy's package repository.
