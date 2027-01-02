# Scottland

Scottland is a Linux desktop that looks after your attention. The window you are working in
sits full size in the middle of the screen. Everything else stays in sight around it,
shrinking toward the sides and settling into the edges as small live widgets, so nothing is
ever lost and nothing barges in on you. When something needs you it glows, and you go to it
when you are ready.

**[Install Scottland on Omarchy](#install-and-upgrade-on-omarchy)** from Scottland’s signed
package repository. Current Omarchy support is 4.5 and 4.6 on x86_64. Your Omarchy installation
stays in place; Scottland is an additional desktop you can choose from Omarchy’s
**System > Switch Desktop** menu. On Omarchy 4.5 and 4.6 x86_64, **Add Plugin** accepts this
repository’s URL; enable **Scottland Setup** to open the visible guide. Adding the entry alone
does not install the desktop packages.

![One window takes the center of the screen while the others shrink away to the sides](docs/media/hero.webp)

Want to see more? Watch [What If Desktops Were Fun Again? Meet Scottland for Omarchy](https://youtu.be/U5iN1Ysjg0s).

Most desktops cope with a busy day by hiding things: in workspaces, in tabs, behind a grid.
Scottland goes the other way. When you are juggling a dozen apps and a handful of coding
agents, the hard part is not arranging windows. It is knowing where your attention is needed.
So Scottland keeps everything in view and draws your eye to whatever needs you next.

It also cheerfully embraces the messy desk. Floating, overlapping windows are how people
really work, and Scottland doubles down on them. We don't think tiling is the best way to
organize windows. Instead of forcing them into a grid, Scottland helps you manage the pile and
shows you where you are needed. We use it all day, and we love it. We think you will too.

Scottland is built on [Wayfire](https://wayfire.org/). It brings to life Scott Jenson's
"working memory" desktop from his KDE Akademy 2026 talk,
[Are we really going to use the same Desktop UX forever?](https://media.ccc.de/v/kde2026-7-are_we_really_going_to_use_the_same_desktop_ux_forever),
with his blessing. Scottland is an independent project, not his.

## What makes it different

### Windows shrink instead of hiding

The middle of the screen is where you work, and windows there are always full size. Slide one
toward either side and it smoothly scales down, smaller the farther it goes. It is still the
real app, live and clickable, with its layout untouched: you can keep an eye on a build, a
chat or a video while it sits out of your way. Bring it back to the middle and it is full size
again.

![A window dragged from the center toward the side of the screen, shrinking as it goes](docs/media/shrink.webp)

### The edges are your shelf

Push a window all the way to a screen edge and it turns into a widget: a small, live stand-in
that still tells you what is in the window. Every app gets one, with no support needed from
the app. Click a widget and its window comes back to the center. Need more room? Tap Super+M
to shrink every widget down to its icon, tap again to tuck them away completely, and once more
to bring them all back.

![A window pushed onto the screen edge becomes a small widget, then comes back to the center](docs/media/widgets.webp)

### Buried windows peek out

When a window ends up behind others, Scottland nudges it so a strip keeps peeking out wherever
there is room, and you can see at a glance that it is there. This is the whole point of
Scottland: where a window sits tells you how much it matters right now, not an address you
have to memorize.

![Windows behind the front window each keep a strip in view](docs/media/peek.webp)

### Window mode: the whole desktop from the home row

Hold Alt for a moment and every window and widget lights up with a letter. Now the keyboard
runs the desktop:

![Window mode: every window and widget on the desktop wearing a large letter](docs/media/still-window-mode.png)

| Key | What it does |
|---|---|
| A window's letter | Jump to it. Keep pressing to step it between the center, the sides and the edges, or double-tap to send it straight to the edge as a widget. |
| Hold the focused window's letter | **Solo**: it takes the center and the other center windows step aside. |
| Hold another window's letter | **Pair**: it lines up side by side with the window you were in. |
| Space | **Filter**: type part of a title or app name and only the matching windows stay in view. |
| \ | **Gather**: pull the windows at the sides in close around the center. |
| Tab, Shift+Tab | Step through windows and widgets. |
| Arrow keys | Move the selected window. Ctrl+arrows resize it. |
| F4 | Close the selected window. |

Let go of Alt and you are back at work. In a hurry? A quick Alt+Tab flips between the windows
in the center without waiting for the letters.

![Holding Alt puts a letter on every window; pressing one brings that window forward](docs/media/window-mode.webp)

### Solo and pair

Solo clears the center for one window and sends the rest to the sides. Pair puts two windows
side by side at their own sizes, shrinking them together only if they would not fit. Both are
a single hold, from the keyboard, the pointer or the touchpad. Nothing gets locked: afterwards
you move things around exactly as before.

![Two windows settle side by side in the center of the screen](docs/media/pair.webp)

### It protects your attention

A terminal bell or an app that wants focus never steals the screen. Instead the window, or
its widget, gently breathes a colored halo until you go to it. A desktop notification can
light up its app's window the same way. You can plug in your own attention sources too, which
makes Scottland a lovely place to run a handful of coding agents: the one waiting on you glows,
and you go to it when you are ready.

Go full screen and Scottland takes the hint: the widgets slide away, and on Omarchy your
notifications are held until you come back. Nothing is lost, only saved for later.

![A window in the background breathes a colored halo until it is brought to the front](docs/media/attention.webp)

### The goo

Our favorite part. The glow around your windows is one living liquid for the whole screen. It
reaches across when two windows come close, stretches and snaps when they part, ripples when
you grab or drop a window, and carries each window's color through it like dye in water. It
is how you see focus and attention at a glance, and it is a joy to play with.

![The liquid glow around a window ripples and bridges across to its neighbors](docs/media/goo.webp)

### Make it yours

Scottland Settings (Super+,) lets you tune the layout, the goo, window mode, translucency,
widgets and the sunrise-to-sunset light and dark switch, live.

## Even better with Yoohoo and Agentd

If you work with coding agents, we strongly suggest installing these two alongside Scottland
for more complete agent harness integration:

- [Yoohoo](https://github.com/clickety-clacks/yoohoo): "Darling, your window would like a
  word." A breathing border, a soft pop and a bell menu for Omarchy that gathers up the
  windows that want you.
- [Agentd](https://github.com/clickety-clacks/agentd): a truthful local registry and event
  stream for your running coding agents, so the desktop can know which agents are running and
  which are waiting on you.

Put them together and you get Cmd+Tab for agents: hold Super and tap Tab to step through the
agents that are waiting on you, then let go to land in that agent's window.

![Stepping through the agents that are waiting and landing in one agent's window](docs/media/agent-switch.webp)

## Why it works this way

Scottland follows a short set of [tenets](docs/tenets.md), and the first one says it all: the
window manager's job is your attention, not your windows. Workspaces put things out of sight,
and out of sight becomes out of mind. Tiling resizes your windows to fit a grid. Scottland
keeps everything in view and does the gentlest thing that gets a window out of your way: move
it first, scale it second, and resize it only when you ask.

## Install and upgrade on Omarchy

**Verified public install.** The signed packages are available for x86_64 Omarchy 4.5 and 4.6.
The no-update archive installer was tested on stock Omarchy 4.5.0-3. A local Scottland
0.3.0 build runs on Apple Silicon with Omarchy Mac 4.0.2. The public installer and signed
package repository currently serve x86_64 only; there is no public signed-package install
route for ARM Omarchy/Asahi, including official Omarchy 4.5 on ARM.

**Omarchy 4.6:** supported from Scottland 0.4.18, tested on Omarchy 4.6.3-1. On 4.6, Add Plugin and
the signed repository steps below both install it. Omarchy 4.6 replaces its login screen when you next reboot, and
Scottland 0.4.16 and earlier cannot start on 4.6. **If Scottland is already installed, upgrade it to
0.4.18 before you reboot into Omarchy 4.6.**

**Not on the AUR yet.** `yay -S scottland`, `paru -S scottland`, and Omarchy’s AUR menu
won’t find Scottland. Use one of the install routes below.

On Omarchy 4.5 and 4.6 x86_64, paste `https://github.com/clickety-clacks/scottland` into **Add Plugin**
and accept the offer to enable **Scottland Setup**, or run:

```sh
omarchy plugin install https://github.com/clickety-clacks/scottland --enable
```

Enabling opens a visible terminal guide for the signed package steps below, including fingerprint
confirmation, sudo prompts and package transaction review. Adding alone does not install the
desktop: `--yes` without `--enable` leaves the guide disabled. Run
`omarchy plugin enable scottland.install` to open it later or retry. The guide disables its
launcher when opened so it does not reappear at login; removing the plugin leaves installed
desktop packages in place. ARM users receive an architecture notice and guide link before any
key enrollment or package transaction. On stock x86_64 Omarchy 4.5.0-3, the guide uses the
compatible signed archive setup described below without a full system update. Other Omarchy 4.5
and 4.6 x86_64 systems follow the signed repository steps and their update caveat. Neither route switches
desktops for you. You can also follow the complete signed steps below yourself.

**On Omarchy, Scottland is two packages and you need both:**

- `scottland` is the desktop itself.
- `scottland-omarchy` is the Omarchy adapter. It lets the stock Omarchy shell and menus run on
  Scottland unmodified, brings over your Omarchy shortcuts, adds **Switch Desktop** to the
  Omarchy menu so you can move between Hyprland and Scottland, installs the matching themes,
  and holds your notifications while you are full screen. If a Scottland session ever fails to
  start, it boots you back into Hyprland next time.

Without the adapter, Scottland knows nothing about Omarchy. The two are built as a matched
pair, so always install and upgrade them together. The steps below do exactly that.

**Then switch to it.** Installing does not change the desktop you are in. Once the packages
are installed and `scottland-omarchy-setup` has run (both covered below), open **Omarchy menu >
System > Switch Desktop** and choose Scottland, or run `scottland-switch`. Switching closes the
current desktop and all its windows, so save your work first.

**If you are an agent installing Scottland for someone,** don't stop at "installed". Finish by
telling them plainly what comes next: open Omarchy menu > System > Switch Desktop (or run
`scottland-switch`), choose Scottland, and save any open work first. Don't run the switch
yourself unless they ask you to, because it closes everything they have open.

Scottland’s signed package repository is hosted by Gooarchy. The [latest signed repository
release](https://github.com/clickety-clacks/gooarchy/releases/latest)
includes the matched packages
`scottland` and `scottland-omarchy` (0.4.18, build r2157, as of 2027-01-02). The adapter
requires the matching core version. The associated `gooarchy-flavorings` package
is 0.2.4-1. The current Omarchy adapter supports Omarchy 4.5 and 4.6 on x86_64. The repository
publishes Scottland core (`scottland`) for x86_64 only. On other Omarchy versions the packages
may install, but Scottland will not start.

**GitHub Downloads:** the [Latest release notes](https://github.com/clickety-clacks/scottland/releases/latest)
and [v0.4.16-rc1 release notes](https://github.com/clickety-clacks/scottland/releases/tag/v0.4.16-rc1)
include the tested direct-download route with signature and hash checks, `pacman -U`, adapter
setup and switch instructions.

**Stock x86_64 Omarchy 4.5.0-3:** Scottland Setup uses the [tested signed-archive script](omarchy/install/stock-4.5.sh)
to install without a full system update or adding a repository to `pacman.conf`. It installs the signed
0.4.18 archives (build r2157) attached to the [v0.4.18-rc10 pre-release](https://github.com/clickety-clacks/scottland/releases/tag/v0.4.18-rc10). For manual setup,
download and inspect that script at the pinned commit, then run it:

```sh
curl --fail --location --output stock-4.5.sh \
  https://raw.githubusercontent.com/clickety-clacks/scottland/4504b83167d594cce45472315c4911cc4ca6647d/omarchy/install/stock-4.5.sh
less stock-4.5.sh
bash stock-4.5.sh
```

The script first checks that you are on stock x86_64 Omarchy 4.5.0-3. It shows and verifies
the signing-key fingerprint and asks before enrolling the key. If an installed dependency has
a different version, it stops before the package transaction. It does not run `omarchy update`
or switch desktops. Save your work before switching; when setup finishes, continue at step 6.

**Omarchy 4.6, other Omarchy 4.5 x86_64 systems, and later repository upgrades:** use the signed
repository steps below. The known update conflict applies to this route; do not continue
after a failed update. The archive setup above is specific to its stated baseline.

1. Download Gooarchy’s public signing key and display its fingerprint:

   ```sh
   curl --fail --location --output gooarchy.asc \
     https://raw.githubusercontent.com/clickety-clacks/gooarchy/85d94e7d426fe96b169a217805511080f6ad7b4b/packaging/keys/gooarchy.asc
   gpg --show-keys --with-fingerprint gooarchy.asc
   ```

   Once the fingerprint matches `F56B 5368 815D 6C60 7C41 265A 69FC C98C 28CD 08EC`,
   add and locally sign the key:

   ```sh
   sudo pacman-key --add gooarchy.asc
   sudo pacman-key --lsign-key F56B5368815D6C607C41265A69FCC98C28CD08EC
   ```
2. Open `/etc/pacman.conf` with `sudoedit` and add this section if it is not already present:

   ```ini
   [gooarchy]
   Server = https://gooarchy.com
   SigLevel = PackageRequired DatabaseOptional
   ```
3. Update Omarchy before installing from the signed repository. Use this command for future
   full-system upgrades too:

   ```sh
   omarchy update
   ```

   **Known issue for Omarchy 4.5.0-3:** an incompatible titlebars package can make this update
   fail ([upstream issue #17705](https://github.com/omacom/omarchy/issues/17705)); Omarchy marks
   it fixed for 4.6.0. If `omarchy update` fails, stop the signed-repository route. Continue only
   after it succeeds and `pacman -Q omarchy` reports Omarchy 4.5 or 4.6; the adapter does not
   support other Omarchy versions. On stock x86_64 Omarchy 4.5.0-3, use the verified
   script above as the tested alternative.
4. Once the update succeeds (Omarchy 4.5 or 4.6), and before you reboot, install the desktop, adapter and
   matching themes together. Review the proposed transaction before accepting it.

   ```sh
   sudo pacman -S scottland scottland-omarchy gooarchy-flavorings
   pacman -Q scottland scottland-omarchy gooarchy-flavorings
   ```
5. Set up the adapter as your normal user:

   ```sh
   scottland-omarchy-setup
   ```
6. Save your work, then select **Scottland** in **Omarchy menu > System > Switch Desktop**.
   You can also open the switch dialog with `scottland-switch`. Switching closes the current desktop and its windows.

**Before updating Omarchy,** run `scottland-compat --next`. It says whether Scottland has been
tested with the Omarchy version you would get, and what to do if not (`--json` for agents; exit
status 0 supported, 1 not supported, 2 could not tell). Scottland also checks once a day, and shows
a notice if the version on offer is untested and another when it is ready. If you update anyway, an untested version
stops `omarchy update` before it changes anything, and all other system updates wait with it. In a
terminal you are asked whether to remove `scottland-omarchy`: answer **n** to stay on your current
Omarchy with Scottland, or **y** to remove Scottland’s adapter and update to plain Omarchy. The
supported versions are in [`omarchy/compat.json`](omarchy/compat.json).

A package upgrade does not replace code already loaded by a running Wayfire
session. Enter a new Scottland session to use the new package, or use
`scottland-reload` from that session when an in-place reload is appropriate. A
development plugin linked under `~/.local/share/scottland/dev` can take
precedence over `/usr/lib` on reload; remove or deliberately update that
development selection before attributing a running result to the newly
installed package. Keep your user config files when upgrading.

After installing or upgrading `scottland-omarchy`, rerun
`scottland-omarchy-setup` so the per-user menu, themes, shortcut report and
screen-sharing setup match the installed adapter. Read its output for the
result of the portal build and replacement described under Running it.

On a non-Omarchy Arch desktop, install only the `scottland` package from the
[latest Scottland release](https://github.com/clickety-clacks/scottland/releases/latest)
(v0.3.8 as of 2026-12-03). That release is separate from Gooarchy's signed
repository and currently trails it: the 0.4 packages there are newer.

If a prior `make dev-install` selected a development snapshot, inspect the
links under `~/.local/share/scottland/dev` and preserve any personal files
before changing them. From that checkout, `make dev-uninstall` removes its
development selection and several linked command/config paths, including
`~/.config/scottland/scottland.ini`; run it only when those paths belong to the
development install and you have saved anything personal. It does not uninstall
the Arch packages. Start a fresh Scottland session afterward to select the
packaged plugin.

After installing the packages, agents working on Scottland should install and read the
[Core Scottland skill](core/agents/skills/scottland/SKILL.md). On Omarchy, also
install and read the separate
[Scottland Omarchy adapter skill](omarchy/agents/skills/scottland-omarchy/SKILL.md).
For Gooarchy distribution or configuration work, also install and read the
[Gooarchy skill](https://github.com/clickety-clacks/gooarchy/blob/main/agents/skills/gooarchy/SKILL.md).
Their package directories are, respectively,
`/usr/share/scottland/agents/skills/scottland/`,
`/usr/share/scottland/agents/skills/scottland-omarchy/`, and
`/usr/share/gooarchy/agents/skills/gooarchy/`. When a package provides the
adapter skill in Scottland's shared skills directory, Scottland's login hook
links it into each installed agent harness alongside the Core skill at the
next fresh Scottland login. Confirm each applicable skill is available in
your agent's skills directory before using it; for Codex that directory is
`~/.codex/skills`.

## Running it

On Omarchy, after installing the packages, run `scottland-omarchy-setup` once.
To enable the generic Sunlight scheduler, also opt in to the separate
`scottland-sunlight` package; it is not included in the combined repository
transaction above.
Setup builds Gooarchy's `xdg-desktop-portal-wlr` from
[its fork](https://github.com/clickety-clacks/xdg-desktop-portal-wlr) with
`makepkg`, then replaces Arch's portal package through pacman. This is a
separate setup step after the repository package transaction; it may synchronize
build dependencies itself. Do not preinstall them separately.

Then choose **Omarchy menu > System > Switch Desktop** and select Scottland.
The dialog warns that switching closes the current desktop and all its windows,
so save your work first. The selected desktop becomes the next login session.

The adapter opens a plain-text report when it changes or cannot import shortcuts. By default it
stays at `~/.local/state/scottland/omarchy-overrides.txt` (under `$XDG_STATE_HOME` when set); see
[the report format and flavoring hook](docs/omarchy-overrides.md).

By hand, from a text console (for example Ctrl+Alt+F3): `start-scottland`.

Quit with Ctrl+Alt+Backspace or Super+Shift+Escape. Super+Enter opens a terminal.

## Testing

See [Running Scottland journeys](docs/journeys.md) for setup, commands and evidence locations.

    tests/shell-probe.sh 25                                         # stock shell, no shim: logs every Hyprland call
    PROBE_SHIM=omarchy/shim/scottland-hyprshim tests/shell-probe.sh 25   # same, answered by the shim

The probe runs headless and sandboxed (own D-Bus, sandbox HOME, service commands stubbed out).

## Development

    make dev-install    # build the plugin; symlink plugin, config and launcher from this repo
    make package        # build and install the Arch package

Wayfire plugins only load into the Wayfire version they were built against, so rebuild after
Wayfire updates.

A development install selects a committed snapshot from this checkout; it is not an ordinary
package upgrade, and a valid development plugin takes precedence over the packaged one.
`make dev-uninstall` removes the development selection and linked commands, and also removes
`~/.config/scottland/scottland.ini`: preserve personal configuration first, then verify the
packaged plugin in a fresh login. It does not uninstall packages.

### Rehearsing a reload

Before reloading anyone's live session, rehearse that exact reload headless on a test machine,
never the user's daily machine. Use two source checkouts there, both built (`make plugin`,
`make test-hooks`): OLD at the commit the live session runs, NEW at the build you want to load.
Give both as absolute paths:

```bash
OLD=/absolute/path/to/old-checkout
NEW=/absolute/path/to/new-checkout
cd "$NEW"
SCOTTLAND_HEADLESS_DIR="$OLD/build/hl-rehearsal" tests/reload-rehearsal-test.sh "$OLD"
```

It starts a headless session on OLD's build, opens windows and widgets with real input, reloads it
in place into NEW's plugin as `scottland-reload` does, checks that it survived, still renders and
still takes input, then stops the session and removes what it created. For a change that touches
something it doesn't exercise, do the same by hand with `tests/headless.sh` (`start`, `run`, `ipc`,
`stop`), screenshots and real input.

## Repository layout

| Path | Package | What |
|---|---|---|
| `core/plugin/` | `scottland` | Wayfire layout plugin (C++, meson) |
| `core/config/` | `scottland` | Default Wayfire config |
| `core/session/` | `scottland` | `start-scottland` launcher and login-session entry |
| `core/autostart.d/07-solar-theme`, `core/libexec/scottland-solar-theme` | `scottland-sunlight` | Standalone sunrise/sunset scheduler for the standard light/dark preference |
| `omarchy/shim/` | `scottland-omarchy` | `scottland-hyprshim`: serves Hyprland's IPC sockets from Wayfire's IPC so the stock Omarchy shell, `hyprctl` and Quickshell run unmodified. Unsupported requests are logged to `~/.local/state/scottland/hyprshim.log` |
| `omarchy/shell-plugins/` | `scottland-omarchy` | Replacements for Hyprland-only shell plugins (workspaces, displays) |
| `omarchy/bin/` | `scottland-omarchy` | `scottland-switch` and setup for per-user menu entries, default themes and the screen-sharing portal |
| `omarchy/themes/` | `scottland-omarchy` | Watercolor Dream Light and Dark Omarchy themes, installed per user when their names are available |
| `omarchy/switch-dialog/` | `scottland-omarchy` | The Switch Desktop dialog (Quickshell, Omarchy theme) |
| `omarchy/helper/` | `scottland-omarchy` | Root helper + polkit rule: sets the autologin session, ends one desktop and starts the other |
| `omarchy/hooks/` | `scottland-omarchy` | Crash guard: a Scottland session that dies in seconds boots Hyprland next time |
| `packaging/` | | Arch PKGBUILDs now; other distros later |

Rule: nothing under `core/` knows Omarchy exists. Omarchy integration lives only in `omarchy/`.

## Creating a subproject

On a fleet client, `make test-hooks`, the checkout build for headless sessions,
automatically runs `make setup` when `ORG_E2E_RUNNER` is set or `org-e2e` is
on PATH. To prepare a checkout without running the checks, use `make setup`.

To declare an independent component, commit its executable native journey at
`components/<name>/tests/e2e/run`. Checkout setup finds these entries in
the selected Git revision, creates a harness alongside each component, and
stages its native command to run from the repository root. Component names
may include nested directories. Other directories are left alone.

Checkout setup, `tests/journeys/run setup`, runs `make test-hooks`. When the
shared runner is available, that build first runs `tools/setup-subproject` with
no arguments to prepare the Core, Omarchy and declared component harnesses.
You can prepare these harnesses before reserving a VM. Use
`tests/journeys/run stage` only for a separate portable Sunlight submission
without the local compositor build.

Use `tools/setup-subproject DIRECTORY` on a fleet submission client to
create a directory and stage its end-to-end harness from committed source.
Set `ORG_E2E_RUNNER` to the shared Python runner or install `org-e2e` on PATH.
Set `SCOTTLAND_REVISION` to select a local commit or ref (default HEAD).
Repeating setup refreshes the source and preserves your local journey edits.

* `tools/setup-subproject components/core` stages the Core Sunlight suites.
  From that directory run `sh org-e2e/run linux`. Compositor journeys use
  the separate checkout-local build and headless testing procedure.
* `tools/setup-subproject components/omarchy` stages the offline signed
  release journey. Before running the VM, set `SCOTTLAND_VM_FIXTURES` to the reserved VM host's
  fixture directory containing `candidate/`, `fixtures/` and `image/`.
  Set `SCOTTLAND_CANDIDATE_REVISION` to the signed candidate's commit. Repeat setup to capture both values in the staged command.
  Run `sh org-e2e/run linux-vm --memory-mib 5632 --cpus 4` from the
  component directory. The suite writes its receipt under the job results.
* For another component, commit its native command and pass it after `--`,
  for example `tools/setup-subproject components/editor -- tests/editor/run`.
  The command runs from the staged source root on the selected platform.

Setup captures the current fixture settings in the managed source and command
bundle. After selecting or changing fixtures, rerun the same setup command.
The refresh preserves custom journey scripts, launchers and extra input files.
