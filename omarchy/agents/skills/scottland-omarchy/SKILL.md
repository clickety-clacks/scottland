---
name: scottland-omarchy
description: >-
  Guidance for Scottland running on Omarchy beside Hyprland. Read with the scottland skill for
  imported shortcuts and their override report, moving displaced shortcuts, using hyprctl and the
  Omarchy shell in Scottland, switching desktops, Omarchy themes, and adapter compatibility. Read it
  before running `omarchy update` or any Omarchy upgrade on a machine with Scottland installed.
---

# Scottland on Omarchy

The `scottland-omarchy` package lets Scottland run on Omarchy beside Hyprland. Read the
`scottland` skill first: everything there holds. This skill covers only what the adapter adds or
changes. The adapter does not modify Hyprland or uwsm. Its per-user setup adds entries to the user's
menu extension and installs its shipped themes. The stock Omarchy shell remains in use, and its
installed scripts are not edited. Inside Scottland only, the shell launch path places adapter-owned
compatibility commands first; currently this makes the workspace-layout action report that layout
cycling is unavailable instead of showing a misleading Hyprland-reload notice. Rerun
`scottland-omarchy-setup` after each adapter package upgrade: a package upgrade alone does not update
The user's menu extension or check the pinned screen-sharing portal. Setup preserves existing
same-named themes.

Inside Scottland, `XDG_CURRENT_DESKTOP` starts with `Scottland`; `scottland-exec --list` lists
running Scottland sessions. An empty list does not establish which desktop is currently active;
check the session manager before advising about the active session.

## Before updating Omarchy

**Run `scottland-compat --next --json` before `omarchy update`, every time.** It checks the Omarchy
version the update would install against the versions Scottland has been tested with.

| Exit | Meaning | Do |
|---|---|---|
| 0 | Supported | Go ahead with the update. |
| 1 | Not supported | Follow `action`, below. |
| 2 | Could not tell | Don't update yet. Tell the user `reason`; retry, or ask at `help`. |

| `action` | Do |
|---|---|
| `upgrade_scottland` | Run `command`: the update installs a newer Scottland that supports it, then rerun `scottland-omarchy-setup`. |
| `wait` | Don't update. Tell the user Scottland hasn't been tested with that version and their desktop keeps working as it is. |
| `upgrade_omarchy` | The installed Omarchy is too old for Scottland. Offer to run `command`. |
| `report` | The check itself failed; see `reason`. |

`scottland-compat --target 4.7` checks any version, and no option checks the installed one.

If the update is run anyway, it stops before changing anything, because `scottland-omarchy`
conflicts with Omarchy versions it hasn't been tested with. In a terminal it then asks **Remove
scottland-omarchy? [y/N]**. This is the user's decision, never yours:

- **No** stops the update. Nothing changes. All other system updates wait too.
- **Yes** removes Scottland's Omarchy adapter and updates. The machine returns to plain Omarchy.
  Once a Scottland that supports the new version is out, install it again.

Don't get around the stop with `IgnorePkg`, `pacman -Rdd` or `--nodeps`: they leave a partly
updated system. `omarchy snapshot restore` undoes an Omarchy update that has already happened, but not
in `/home`, where Omarchy records which migrations have run: after a restore, updating again does
**not** repeat them, such as the 4.6 change of login manager.

The user is also told without asking: a daily check shows one notice when an untested version is
offered and one when Scottland is ready for it (`systemctl --user status scottland-compat-notice.timer`).

The supported versions are listed in `/usr/lib/scottland/compat.json`, and in the repository at
[`omarchy/compat.json`](https://github.com/clickety-clacks/scottland/blob/0.4/omarchy/compat.json).
Its `blocked` entries name older Scottland releases that must be upgraded first.

## Which file to change

| The user wants... | Change |
|---|---|
| Something only in Scottland (a Scottland setting, a Scottland-only shortcut) | `~/.config/scottland/overrides.ini` (see the `scottland` skill) |
| A shortcut changed in both desktops | The Hyprland config, through the `omarchy` skill, with the user's OK. Scottland re-imports it within seconds. |
| Display settings in Scottland | Omarchy's supported `hl.monitor` rules are translated; for a Scottland-specific override use `[output:NAME]` in `~/.config/scottland/overrides.ini` or `scottland-output` (see the `scottland` skill). |
| Theme or wallpaper | Omarchy as usual (`omarchy theme set ...`); Scottland follows the theme colors and wallpaper. |

Never edit Hyprland or Omarchy files without the user's explicit OK. Never edit the adapter's
installed files under `/usr/lib/scottland`, `/usr/share/scottland` or
`/usr/share/scottland-omarchy`.

## Shortcuts

At every Scottland session start, and whenever the Hyprland config changes, the adapter reads the
user's live Hyprland config (`~/.config/hypr/hyprland.lua`) and turns its shortcuts into Scottland
shortcuts. Nothing is copied at install.

- **Kept**: shortcuts that run commands (menus, launchers, media keys, screenshots, toggles),
  release shortcuts (push-to-talk, Super-release), shortcuts that run Lua functions (through the
  Scottland Lua host, `luahost.log`), and shortcuts a config turns on and off per app.
- **Not imported**: window navigation, tiling and layout, workspaces and window groups: Scottland
  has its own window management and no workspaces. Super+W (close) is left unbound so a single
  press can't close a window.
- **Collisions**: on keys Scottland's own features need (its `[scottland]` keys such as Super+M,
  Super+arrows, Alt+Tab; Super+, for Scottland Settings; Super+Ctrl+Alt+R reload; any per-app
  remap's key), Scottland's binding wins and the imported one steps aside. On any other key the
  user's Omarchy shortcut wins over Scottland's generic defaults.

The generated shortcuts are in `$XDG_RUNTIME_DIR/scottland/wayfire.ini`, after the line
`# ---- generated by 50-omarchy-shortcuts`.

### The override report

Every shortcut or mapping Scottland changes or can't import is listed, grouped by reason, in
`${XDG_STATE_HOME:-$HOME/.local/state}/scottland/omarchy-overrides.txt`. It starts with **Your own shortcuts that don't
work in Scottland** (entries marked `[Your custom/changed shortcut]`, including ones from
user-installed Omarchy plugins); the rest are Omarchy defaults (`[Omarchy default]`). Each entry says
what the key did in Omarchy, what it does in Scottland, and why. When new report content appears,
the adapter opens Omarchy's selected coding agent with a prompt to walk through it; if no agent is
selected or its tools are missing, it uses Omarchy's editor launcher. It opens only when the report
content changes.

If setup fails while generating the report (for example, a stale hook treats `--report-only` as a
filename), inspect `SCOTTLAND_HOOKS` and the selected hook under
`${XDG_DATA_HOME:-$HOME/.local/share}/scottland/dev`. When `SCOTTLAND_HOOKS` is unset or invalid,
setup prefers that dev snapshot over the packaged hook. To use the installed package hook for this
setup run, select it explicitly and rerun setup:

```sh
SCOTTLAND_HOOKS=/usr/lib/scottland scottland-omarchy-setup
```

This regenerates the report with the packaged hook. Do not delete or rewrite the user's Omarchy
config or shortcut overrides to resolve hook precedence.

### Moving a displaced shortcut to a free key

Lead with the user's own shortcuts; explain each reason plainly; ask before changing anything.
For a shortcut Scottland displaced, either:

- give its action a free key in Scottland only, in `overrides.ini`:

  ```ini
  [command]
  binding_my_notes = <super> <shift> KEY_N
  command_my_notes = <the command the report entry names>
  ```

  (a key no imported or Scottland shortcut uses); or
- move Scottland's feature to another key (for example `minimize_widget = <super> KEY_N` under
  `[scottland]`), so the user's shortcut comes back on its original key.

Check the key is free first: search `$XDG_RUNTIME_DIR/scottland/wayfire.ini` (imported and
Scottland shortcuts) and `overrides.ini`. The report is regenerated after the change, and because
its content changed it opens again in the coding agent; tell the user what moved where.

## hyprctl and the Omarchy shell inside Scottland

A Hyprland shim serves Hyprland's IPC sockets from Scottland, so Omarchy's shell, its scripts and
`hyprctl` work in Scottland: `monitors`, `clients`, `activewindow`, `workspaces` (one),
`devices`, `getoption`, events, `dispatch exec`, and sending keys. Requests that move, tile or
focus windows the Hyprland way, or switch workspaces, have no Scottland meaning and aren't carried
out; the shim logs each request it can't handle as an `unsupported:` line in
`${XDG_STATE_HOME:-$HOME/.local/state}/scottland/hyprshim.log`. Use `scottland-ctl` (the `scottland` skill) to act on
Scottland's windows, not `hyprctl dispatch`.

Use `hyprctl` from a shell inside Scottland, or through `scottland-exec -- hyprctl ...` from
elsewhere; a shell from Hyprland talks to Hyprland.

Apps launched through Omarchy's launcher (`uwsm-app`) open in Scottland, and get the environment
the Hyprland config sets with `hl.env` (toolkit themes, Wayland hints, the user's own variables).

## Monitor settings

The adapter imports Hyprland `hl.monitor` rules into Scottland's Wayfire output settings. Supported
fields are `disabled`, `mode` (`preferred`, `highres`, `highrr`, `WxH` or `WxH@Hz`), `position`
(`XxY`; directional auto positions become plain `auto`), numeric or automatic `scale`, `transform`
0–7 and `mirror`. The last rule naming an output replaces that output's earlier rule; the last
catch-all (`output = ""`) applies to every other output. A `desc:` rule matches make, model and serial.

`scale = auto` is resolved from the output's physical size and mode before Wayfire reads the
generated config; an explicit numeric scale later in the config, including a Scottland user
override, wins. A named `hl.monitor` rule sent through `hyprctl eval` applies until the next config
rebuild. Unsupported parts of a rule return an error. Other `hyprctl eval` expressions remain
unsupported.

These O30 capabilities ship in v0.3.0, but O30 remains marked candidate while its exact
headless automatic-scale assertion is pending, so do not present the adapter as release-verified
for every monitor or hardware combination. Bit depth, VRR, color management and reserved areas are
not translated.

## Menus and keys

- Omarchy menu > System has **Switch Desktop**, **Reload Scottland** (only inside Scottland),
  **Scottland Settings**, and a Scottland-aware **Logout**. `scottland-omarchy-setup` adds these
  entries to the user's menu extension and installs the Watercolor Dream Light and Dark themes if
  those names are free. After an upgrade, rerun setup to add a newly shipped entry such as Logout.
  In Scottland, Logout closes apps and ends only the Wayfire process owned by that Scottland
  session; in Hyprland it delegates to Omarchy's stock logout. This is merged source behavior,
  while real login-manager return after logout remains unverified (Scottland issue #59).
- Super+Escape in Scottland opens Omarchy's System menu.

## Switching between Scottland and Hyprland

`scottland-switch` opens the Switch Desktop dialog; `scottland-switch --to scottland` or
`--to hyprland` skips the dialog and switches directly. **Either form closes the current desktop
and every window in it.** There is no mode that keeps both desktops running. The dialog warns,
“Switching will close all windows in <current desktop>.” Ask the user to save work and explicitly
agree before invoking either form; never switch on their behalf to test something. The shipped
PolicyKit rule authorizes an active local session without authentication; inactive sessions and
remote callers are denied, so do not promise password-free switching outside an active local
session. W2's close-only behavior ships in v0.3.0, but its exact-head verification remains pending;
do not claim the switch behavior was validated on the published build. The helper sets the SDDM
autologin session to the selected desktop. If Scottland dies
within seconds of starting, the crash guard sets the next boot back to Hyprland.

## Theme and notifications

- Scottland's palette (the widget cards, hint colors, attention color) follows the Omarchy theme
  live, including `omarchy theme set`. A theme's `colors.toml` may set `attention = "#rrggbb"`;
  otherwise its yellow is the attention color.
- Scottland's Sunlight setting, when enabled, switches between an Omarchy day theme and night
  theme (Watercolor Dream Light and Dark by default). Override either in
  `~/.config/scottland/omarchy-solar.ini`:

  ```ini
  [themes]
  day = watercolor-dream-light
  night = watercolor-dream-dark
  ```

  Don't run it alongside another theme scheduler.
- While a fullscreen window is in front, Scottland turns the Omarchy shell's do-not-disturb on, and
  back off afterwards; a do-not-disturb the user already had on stays on.

## What works and what doesn't

Works in Scottland: the Omarchy bar, menus, launcher, theme and wallpaper; command, release and
Lua-function shortcuts; `hyprctl` queries (including output metadata), `dispatch exec`, and the
listed `hl.monitor` rules; theme switching; app environment from `hl.env`.

Not in Scottland:

- Workspaces, tiling, window groups and their shortcuts (by design).
- Hyprland settings other than shortcuts, `hl.env` and the listed monitor fields: window rules,
  animations, gaps, decorations and input settings. Scottland's equivalents, where available, are
  in `~/.config/scottland/`.
- Keyboard layout switching and night light through the shim: not built yet.
- Lock queries report Scottland's actual lock state; other Hyprland-specific session details may
  still be unavailable to Omarchy scripts.
- Window tags (`hyprctl dispatch` tag commands): not supported.

When a user reports an Omarchy feature not working in Scottland, check `hyprshim.log` and
`luahost.log` under `${XDG_STATE_HOME:-$HOME/.local/state}/scottland/` for `unsupported` lines or
errors around that time, and the override report for the key involved.
