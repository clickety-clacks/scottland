#!/usr/bin/env python3
"""The Hyprland shim and Lua host do what callers ask or say they can't (adapter-gaps AG19 and
the visible-failure rule for unsupported requests).

Isolated headless --omarchy session with a fixture HOME (tests/omarchy_fixture.py). Requests go
through the real `hyprctl`, as Omarchy's scripts send them; shortcuts are pressed with stipc keys.
Oracles: files and windows the commands actually produced (Wayfire's own view list, not the
shim's), hyprctl's exit status, and what a shortcut's own Lua code observed.

  tests/omarchy-shim-test.py
"""
import json
import os
import shutil
import sys
import time
import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from omarchy_fixture import OMARCHY, REPO, Checks, Fixture, Session  # noqa: E402

check = Checks()

# Workspace-query edges a real compositor cannot be driven into on demand: two views focused at
# the same timestamp, and no focused output. The shim's own Translator answers these from canned
# Wayfire replies; the session journey below covers the rest of the contract with real hyprctl.
sys.path.insert(0, str(REPO / "omarchy/libexec"))
_loader = SourceFileLoader("hyprshim", str(REPO / "omarchy/shim/scottland-hyprshim"))
hyprshim = importlib.util.module_from_spec(importlib.util.spec_from_loader("hyprshim", _loader))
_loader.exec_module(hyprshim)


class CannedWayfire:
    def __init__(self, outputs, views, focused):
        self.replies = {"window-rules/list-outputs": outputs, "window-rules/list-views": views,
                        "window-rules/get-focused-output": {"info": focused}}

    def call(self, method, data=None):
        return self.replies[method]


def canned_view(view_id, output_id, stamp, title, **extra):
    return {"id": view_id, "output-id": output_id, "last-focus-timestamp": stamp, "title": title,
            "role": "toplevel", "mapped": True, **extra}


canned_outputs = [{"id": 9, "name": "OUT-B"}, {"id": 5, "name": "OUT-A"}]  # listed out of id order
canned_views = [canned_view(13, 5, 50, "older"),
                canned_view(11, 5, 100, "first-tied"),
                canned_view(12, 5, 100, "second-tied", fullscreen=True),
                canned_view(14, 5, 999, "unmapped", mapped=False),
                canned_view(15, 5, 999, "panel", role="desktop-environment")]
for focused, expect_active in ((None, None), ({"id": 77, "name": "GONE"}, None),
                               ({"id": 5, "name": "OUT-A"}, 0), ({"id": 9, "name": "OUT-B"}, 1)):
    translator = hyprshim.Translator(CannedWayfire(canned_outputs, canned_views, focused))
    listed = translator.query("workspaces", "")
    active = translator.query("activeworkspace", "")
    label = focused["name"] if focused else "none"
    check(f"fixture ({label} focused): workspaces lists every output in output-id order",
          [(w["id"], w["name"], w["monitor"], w["monitorID"]) for w in listed]
          == [(1, "1", "OUT-A", 0), (2, "2", "OUT-B", 1)], listed)
    check(f"fixture ({label} focused): the first view wins a last-focus timestamp tie",
          listed[0]["lastwindow"] == hyprshim.address(11) and listed[0]["lastwindowtitle"] == "first-tied"
          and listed[0]["windows"] == 3 and listed[0]["hasfullscreen"] is True, listed[0])
    check(f"fixture ({label} focused): an output without windows is an empty workspace",
          (listed[1]["windows"], listed[1]["lastwindow"], listed[1]["lastwindowtitle"],
           listed[1]["hasfullscreen"]) == (0, "0x0", "", False), listed[1])
    check(f"fixture ({label} focused): activeworkspace is the focused output's workspace, else {{}}",
          active == ({} if expect_active is None else listed[expect_active]), active)

root = REPO / "build/omarchy-shim-fixture"
marks = root / "marks"
fixture = Fixture(
    root,
    modules=["default.hypr.bindings.voxtype"],
    recorders=["mark"],
    commands={
        # Keep the stock launcher, but select the supported terminal explicitly and leave its
        # animation process alive without requiring Omarchy's optional TTE renderer headlessly.
        "xdg-terminal-exec": 'if [ "$1" = "--print-id" ]; then cat "$HOME/.config/xdg-terminals.list"; fi',
        "ttfx": "exit 0",
        "omarchy-screensaver": "exec sleep 60",
    },
    lua=f'''
-- An unsupported call while the config loads must not stop the bindings after it.
hl.config({{ cursor = {{ zoom_factor = 1 }} }})
local mark = "{root}/bin/mark"
-- At run time the same kind of call must fail where the shortcut can see it.
hl.bind("SUPER + F6", function()
  local ok = pcall(hl.config, {{ cursor = {{ zoom_factor = 2 }} }})
  os.execute(mark .. (ok and " config-ok" or " config-failed"))
  ok = pcall(hl.get_config, "cursor.zoom_factor")
  os.execute(mark .. (ok and " get-config-ok" or " get-config-failed"))
  ok = pcall(hl.dispatch, hl.dsp.focus({{ monitor = "NOWHERE-1" }}))
  os.execute(mark .. (ok and " dispatch-ok" or " dispatch-failed"))
  ok = pcall(hl.dispatch, hl.dsp.exec_cmd(mark .. " exec-ran"))
  os.execute(mark .. (ok and " exec-ok" or " exec-failed"))
end)
''')
# Stock screensaver needs a supported terminal (foot here) and its branding text.
(fixture.home / ".config/xdg-terminals.list").write_text("foot.desktop\n")
(fixture.home / ".config/omarchy/branding").mkdir(parents=True)
(fixture.home / ".config/omarchy/branding/screensaver.txt").write_text("Scottland\n")

# A disposable author container may supply a pinned Foot binary without installing it. Place it
# on this fixture's PATH before starting the headless session; otherwise use a system Foot, as on
# an Omarchy host. Reject a configured missing or non-executable path instead of falling back.
test_foot = os.environ.get("SCOTTLAND_TEST_FOOT")
if test_foot is not None:
    foot_path = Path(test_foot)
    try:
        foot_path = foot_path.resolve(strict=True)
    except OSError:
        sys.exit("SCOTTLAND_TEST_FOOT does not resolve to an existing file")
    if not foot_path.is_file() or not os.access(foot_path, os.X_OK):
        sys.exit("SCOTTLAND_TEST_FOOT must resolve to an executable file")
    (fixture.bin / "foot").symlink_to(foot_path)
elif shutil.which("foot") is None:
    sys.exit("foot is required on PATH; set SCOTTLAND_TEST_FOOT to a task-scoped executable")

# Expose the unmodified stock launcher and the helpers it invokes on the session's sanitized PATH.
for name in ("omarchy-launch-screensaver", "omarchy-cmd-missing", "omarchy-toggle-enabled",
             "omarchy-hyprland-monitor-focused"):
    source = OMARCHY / "bin" / name
    if source.is_file():
        (fixture.bin / name).symlink_to(source)

# Author containers can provide the real Hyprland CLI without installing the compositor package.
# On an Omarchy host the test uses the installed `hyprctl` from the normal system PATH.
hyprctl = os.environ.get("SCOTTLAND_TEST_HYPRCTL")
if hyprctl:
    (fixture.bin / "hyprctl").symlink_to(hyprctl)

# These implement only the stock launcher's exact monitor-list query and Hyprland event-socket
# stream; the shim and Wayfire still produce and serve the observations under test.
jq = fixture.bin / "jq"
jq.write_text('''#!/usr/bin/env python3
import json
import sys

if sys.argv[1:] != ["-r", ".[] | .name"]:
    sys.exit(f"unexpected jq query: {sys.argv[1:]}")
for output in json.load(sys.stdin):
    print(output["name"])
''')
jq.chmod(0o755)

socat = fixture.bin / "socat"
socat.write_text('''#!/usr/bin/env python3
import socket
import sys

args = sys.argv[1:]
if len(args) != 3 or args[:2] != ["-U", "-"] or not args[2].startswith("UNIX-CONNECT:"):
    sys.exit(f"unexpected socat request: {args}")
sock = socket.socket(socket.AF_UNIX)
sock.connect(args[2].split(":", 1)[1])
while True:
    data = sock.recv(65536)
    if not data:
        break
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
''')
socat.chmod(0o755)


def views(session):
    reply = session.ipc("window-rules/list-views")
    return reply if isinstance(reply, list) else []


with Session(fixture, "hl-omarchy-shim") as session:
    check("shim answers", session.wait_shim()[0])
    check("Lua host is running", session.wait_lua_host()[0])

    # AG19: a Lua long string, as Omarchy's screensaver launcher writes it.
    target = root / "long-string-ran"
    result = session.hyprctl("dispatch", f"hl.dsp.exec_cmd([[touch {target}]])")
    ok, _ = session.wait(target.exists)
    check("exec_cmd with a [[long string]] runs its command", ok and result.returncode == 0,
          (result.returncode, result.stdout))

    # AG19: Lua strings are bytes. Decimal and hex escapes are the bytes of a UTF-8 name (é, è),
    # \u{...} is UTF-8, and a long string's CR LF line break is one newline (two commands).
    escapes = root / "escapes"
    escapes.mkdir(exist_ok=True)
    cases = {"decimal": (f'hl.dsp.exec_cmd("touch {escapes}/\\195\\169")', ["é"]),
             "hex": (f"hl.dsp.exec_cmd('touch {escapes}/\\xc3\\xa8')", ["è"]),
             "unicode": (f'hl.dsp.exec_cmd("touch {escapes}/\\u{{EA}}")', ["ê"]),
             "long CR LF": (f"hl.dsp.exec_cmd([[touch {escapes}/one\r\ntouch {escapes}/two]])",
                            ["one", "two"])}
    for name, (request, made) in cases.items():
        result = session.hyprctl("dispatch", request)
        ok, _ = session.wait(lambda: all((escapes / m).exists() for m in made))
        check(f"exec_cmd with {name} escapes runs the command Lua would ({', '.join(made)})",
              ok and result.returncode == 0, (result.returncode, sorted(p.name for p in escapes.iterdir())))
    expected = {"é", "è", "ê", "one", "two"}
    check("...and nothing else (no mis-encoded or CR-suffixed names)",
          {p.name for p in escapes.iterdir()} == expected, sorted(p.name for p in escapes.iterdir()))

    # AG19: fullscreen applies only to the stock screensaver; ordinary windows stay windowed.
    ordinary_pid = session.spawn("foot --title=ordinary-window sleep 60")
    ordinary_ok, ordinary = session.wait(lambda: next((v for v in views(session)
                                                       if v.get("app-id") == "foot"
                                                       and v.get("title") == "ordinary-window"
                                                       and v.get("mapped")), None))
    check("ordinary Foot window maps without fullscreen", ordinary_ok and not ordinary.get("fullscreen"),
          ordinary)

    # The stock screensaver launcher opens its terminal.
    launch_log = root / "launch-screensaver.log"
    session.run("env", f"OMARCHY_PATH={OMARCHY}", "sh", "-c",
                f"omarchy-launch-screensaver force >{launch_log} 2>&1 </dev/null &")
    ok, saver = session.wait(lambda: next((v for v in views(session)
                                           if v.get("app-id") == "org.omarchy.screensaver"
                                           and v.get("mapped")
                                           and v.get("fullscreen")), None), timeout=20)
    check("omarchy-launch-screensaver opens its mapped terminal fullscreen", ok,
          (launch_log.read_text()[-400:] if launch_log.exists() else "",
           [v.get("app-id") for v in views(session)]))
    ordinary_id = ordinary["id"] if ordinary else None
    ordinary = next((v for v in views(session) if v.get("id") == ordinary_id), {})
    check("fullscreen screensaver leaves the ordinary Foot window windowed",
          bool(ordinary) and not ordinary.get("fullscreen"), ordinary)
    session.terminate(*session.owned("org[.]omarchy[.]screensaver"))
    session.terminate(ordinary_pid)

    # Unsupported requests fail visibly: hyprctl exits non-zero with the shim's error.
    for args in (["dispatch", 'hl.dsp.focus({ monitor = "NOWHERE-1" })'],
                 ["keyword", "monitor", "NOWHERE-1,disable"],
                 ["switchxkblayout", "all", "next"],
                 ["binds"], ["cursorpos"], ["-j", "layers"],
                 ["getoption", "cursor:zoom_factor"]):
        result = session.hyprctl(*args)
        check(f"unsupported `hyprctl {' '.join(args)}` fails visibly",
              result.returncode != 0 and result.stdout.startswith("error:"),
              (result.returncode, result.stdout[:120]))
    # Omarchy monitor translation now supports this eval command. Keep the
    # acceptance assertion aligned with the command's shipped behavior.
    result = session.hyprctl("eval", 'hl.monitor({ output = "NOWHERE-1", scale = 1.5 })')
    check("hyprctl eval accepts a translated hl.monitor rule",
          result.returncode == 0 and result.stdout.strip() == "ok",
          (result.returncode, result.stdout[:120]))
    for args in (["-j", "monitors"], ["-j", "clients"], ["-j", "getoption", "general:gaps_out"]):
        result = session.hyprctl(*args)
        valid = False
        try:
            json.loads(result.stdout)
            valid = True
        except ValueError:
            pass
        check(f"supported `hyprctl {' '.join(args)}` still succeeds", result.returncode == 0 and valid,
              (result.returncode, result.stdout[:120]))

    # O2 workspaces/activeworkspace: each output is one workspace. Real hyprctl answers are
    # checked against Wayfire's own outputs, views, focused output and focused view.
    def hypr_json(*args):
        result = session.hyprctl("-j", *args)
        try:
            return json.loads(result.stdout)
        except ValueError:
            return None

    def wf_outputs():
        reply = session.ipc("window-rules/list-outputs")
        return sorted(reply, key=lambda o: o["id"]) if isinstance(reply, list) else []

    def wf_focused_output():
        return (session.ipc("window-rules/get-focused-output").get("info") or {}).get("id")

    def wf_view(title):
        return next((v for v in views(session) if v.get("title") == title and v.get("mapped")), None)

    def wf_counts():
        toplevels = [v for v in views(session) if v.get("role") == "toplevel" and v.get("mapped")]
        return [sum(v.get("output-id") == o["id"] for v in toplevels) for o in wf_outputs()]

    def client_address(title):
        return next((c["address"] for c in hypr_json("clients") or [] if c["title"] == title), None)

    def contract(outputs):
        """What every workspaces answer must hold: one per output, in output-id order, with
        stable ids, and Wayfire's own window count per output."""
        listed = hypr_json("workspaces") or []
        return ([(w["id"], w["name"], w["monitor"], w["monitorID"]) for w in listed]
                == [(i + 1, str(i + 1), o["name"], i) for i, o in enumerate(outputs)]
                and [w["windows"] for w in listed] == wf_counts()), listed

    def focus(title):
        session.ipc("window-rules/focus-view", {"id": wf_view(title)["id"]})
        return session.wait(lambda: ((session.ipc("window-rules/get-focused-view").get("info") or {})
                                     .get("title") == title))[0]

    first_output = wf_outputs()[0]
    session.ipc("wayfire/create-headless-output", {"width": 1280, "height": 720})
    ok, outputs = session.wait(lambda: len(wf_outputs()) == 2 and wf_outputs())
    check("a second output appears", ok, outputs)
    second = next(o for o in outputs if o["id"] != first_output["id"])
    first_index = [o["id"] for o in outputs].index(first_output["id"])
    second_index = 1 - first_index
    ok, listed = session.wait(lambda: contract(outputs)[0] and contract(outputs)[1])
    check("workspaces lists both outputs as workspaces 1 and 2 in output order", ok, listed)
    empty = listed[second_index] if ok else {}
    check("the new output is an empty workspace",
          (empty.get("windows"), empty.get("lastwindow"), empty.get("lastwindowtitle"),
           empty.get("hasfullscreen")) == (0, "0x0", "", False), empty)

    pids = [session.spawn(f"foot --title={title} sleep 120") for title in ("ws-alpha", "ws-bravo")]
    ok, _ = session.wait(lambda: wf_view("ws-alpha") and wf_view("ws-bravo"))
    for title, x in (("ws-alpha", 150), ("ws-bravo", 700)):
        session.ipc("window-rules/configure-view", {
            "id": wf_view(title)["id"], "output_id": first_output["id"],
            "geometry": {"x": x, "y": 200, "width": 500, "height": 350}})
    session.wait(lambda: all((wf_view(t) or {}).get("output-id") == first_output["id"]
                             for t in ("ws-alpha", "ws-bravo")))
    pids.append(session.spawn("foot --title=ws-charlie sleep 120"))
    ok, charlie = session.wait(lambda: wf_view("ws-charlie"))
    session.ipc("window-rules/configure-view", {
        "id": charlie["id"], "output_id": second["id"],
        "geometry": {"x": 200, "y": 150, "width": 600, "height": 400}})
    ok, charlie = session.wait(lambda: (lambda v: v if v and v.get("output-id") == second["id"]
                                        else None)(wf_view("ws-charlie")))
    check("three windows map, one moved to the second output", ok and wf_view("ws-alpha")
          and wf_view("ws-bravo"), [(v.get("title"), v.get("output-id")) for v in views(session)])

    focus("ws-alpha")
    check("Wayfire focuses ws-bravo", focus("ws-bravo"))
    ok, listed = session.wait(lambda: contract(outputs)[0] and contract(outputs)[1])
    here = listed[first_index] if ok else {}
    check("the first workspace's last window is the most recently focused one (ws-bravo)",
          here.get("lastwindowtitle") == "ws-bravo" and here.get("lastwindow") == client_address("ws-bravo")
          and here.get("hasfullscreen") is False, here)
    check("the second workspace's last window is its only window (ws-charlie)",
          listed[second_index]["lastwindowtitle"] == "ws-charlie" if ok else False, listed)
    active = hypr_json("activeworkspace")
    check("activeworkspace is the focused output's workspace",
          wf_focused_output() == first_output["id"] and active == listed[first_index], active)

    check("Wayfire focuses ws-charlie", focus("ws-charlie"))
    ok, active = session.wait(lambda: (lambda a: a if a and a.get("monitor") == second["name"] else None)(
        hypr_json("activeworkspace")))
    check("focus moving to the second output moves activeworkspace with it",
          ok and wf_focused_output() == second["id"] and active["id"] == second_index + 1
          and active["lastwindowtitle"] == "ws-charlie" and active["windows"] == 1
          and active["lastwindow"] == client_address("ws-charlie"), (wf_focused_output(), active))
    ok, listed = contract(outputs)
    check("...and the first workspace still reports ws-bravo as its last window",
          ok and listed[first_index]["lastwindowtitle"] == "ws-bravo", listed)

    check("Wayfire focuses ws-alpha", focus("ws-alpha"))
    ok, active = session.wait(lambda: (lambda a: a if a and a.get("monitor") == first_output["name"]
                                       else None)(hypr_json("activeworkspace")))
    ok2, listed = contract(outputs)
    check("focus back on the first output: activeworkspace follows, ws-alpha is its last window",
          ok and ok2 and active == listed[first_index] and active["lastwindowtitle"] == "ws-alpha",
          (active, listed))
    check("clients place each window on its output's workspace, with Wayfire's geometry",
          all(next((c for c in hypr_json("clients") or [] if c["title"] == t), {}).get("workspace", {})
              .get("id") == index + 1
              and next(c for c in hypr_json("clients") if c["title"] == t)["at"]
              == [int(wf_view(t)["geometry"]["x"]), int(wf_view(t)["geometry"]["y"])]
              and next(c for c in hypr_json("clients") if c["title"] == t)["size"]
              == [int(wf_view(t)["geometry"]["width"]), int(wf_view(t)["geometry"]["height"])]
              for t, index in (("ws-alpha", first_index), ("ws-bravo", first_index),
                               ("ws-charlie", second_index))),
          [(c["title"], c["workspace"], c["at"], c["size"]) for c in hypr_json("clients") or []])
    monitors = {m["name"]: m for m in hypr_json("monitors") or []}
    check("each workspace's monitor reports that output's Wayfire geometry",
          all((monitors.get(o["name"], {}).get("x"), monitors.get(o["name"], {}).get("y"),
               monitors.get(o["name"], {}).get("activeWorkspace", {}).get("id"))
              == (int(o["geometry"]["x"]), int(o["geometry"]["y"]), i + 1)
              for i, o in enumerate(wf_outputs())), (monitors, wf_outputs()))

    session.ipc("wm-actions/set-fullscreen", {"view_id": charlie["id"], "state": True})
    ok, _ = session.wait(lambda: (wf_view("ws-charlie") or {}).get("fullscreen"))
    ok2, listed = session.wait(lambda: (lambda c: c[0] and c[1][second_index]["hasfullscreen"] and c[1])(
        contract(outputs)))
    check("a fullscreen window marks only its own workspace hasfullscreen",
          ok and ok2 and listed[first_index]["hasfullscreen"] is False, listed)
    focus("ws-charlie")
    active = hypr_json("activeworkspace") or {}
    check("activeworkspace on that output reports hasfullscreen",
          active.get("monitor") == second["name"] and active.get("hasfullscreen") is True, active)
    session.ipc("wm-actions/set-fullscreen", {"view_id": charlie["id"], "state": False})
    ok, active = session.wait(lambda: (lambda a: a if a and a.get("hasfullscreen") is False else None)(
        hypr_json("activeworkspace")))
    check("leaving fullscreen clears hasfullscreen", ok, active)

    session.terminate(*pids)
    session.ipc("wayfire/destroy-headless-output", {"output": second["name"]})
    ok, listed = session.wait(lambda: len(wf_outputs()) == 1 and contract(wf_outputs())[0]
                              and contract(wf_outputs())[1])
    check("with the second output gone, workspaces lists only the remaining output", ok, listed)
    active = hypr_json("activeworkspace") or {}
    check("...and activeworkspace is that output's workspace",
          ok and active == listed[0] and active.get("monitor") == first_output["name"], active)

    # The Lua host: an unsupported call at load time didn't stop later bindings; at run time a
    # shortcut sees unsupported calls and refused dispatches fail, and supported ones succeed.
    session.key("KEY_LEFTMETA", True)
    session.tap("KEY_F6")
    session.key("KEY_LEFTMETA", False)
    expected = {("mark", "config-failed"), ("mark", "get-config-failed"),
                ("mark", "dispatch-failed"), ("mark", "exec-ok"), ("mark", "exec-ran")}
    ok, calls = fixture.wait_calls(lambda c: expected <= set(c))
    check("a binding after a load-time hl.config still loads", ("mark", "config-failed") in calls,
          calls)
    check("a shortcut sees unsupported hl.config / hl.get_config fail",
          {("mark", "config-failed"), ("mark", "get-config-failed")} <= set(calls), calls)
    check("a shortcut sees a refused dispatch fail", ("mark", "dispatch-failed") in calls, calls)
    check("a shortcut's supported exec dispatch succeeds and runs",
          {("mark", "exec-ok"), ("mark", "exec-ran")} <= set(calls), calls)

    # `hyprctl reload` re-reads the config now: Voxtype installed after login gets its F9 keys,
    # as omarchy-voxtype-install expects.
    before = len(fixture.calls())
    session.tap("KEY_F9")
    time.sleep(0.5)  # an intended hold: nothing is bound to F9 yet
    check("F9 does nothing before Voxtype is installed",
          not [c for c in fixture.calls()[before:] if c[0] == "voxtype"], fixture.calls()[before:])
    fixture.command("voxtype")
    result = session.hyprctl("reload", timeout=60)
    check("hyprctl reload succeeds", result.returncode == 0 and result.stdout.strip() == "ok",
          (result.returncode, result.stdout))
    ok, _ = session.wait(lambda: "voxtype record start" in session.config())
    check("reload rebuilt this session's config (not the machine's live one)", ok)
    # Readiness: Wayfire has applied the rebuilt file once its own copy of the option has it.
    ok, _ = session.wait(lambda: all("KEY_F9" in json.dumps(
        session.ipc("wayfire/get-config-option", {"option": option}))
        for option in ("command/bindings", "scottland/shortcuts")), timeout=10)
    session.key("KEY_F9", True)
    ok, calls = fixture.wait_calls(lambda c: ("voxtype", "record start") in c[before:])
    check("after reload, F9 runs voxtype record start", ok, calls[before:])
    session.key("KEY_F9", False)
    ok, calls = fixture.wait_calls(lambda c: ("voxtype", "record stop") in c[before:])
    check("after reload, F9 release runs voxtype record stop", ok, calls[before:])

    # A Hyprland config that no longer parses: `hyprctl reload` says so, and the session keeps
    # the shortcuts it had (the config builder keeps its last config).
    hypr = fixture.home / ".config/hypr/hyprland.lua"
    good = hypr.read_text()
    hypr.write_text("this is not valid lua !!!!\n")
    result = session.hyprctl("reload", timeout=60)
    check("hyprctl reload of a broken config fails visibly",
          result.returncode != 0 and result.stdout.startswith("error:") and "hyprland.lua" in result.stdout,
          (result.returncode, result.stdout))
    check("the session's config still has the F9 shortcuts", "voxtype record start" in session.config())
    before = len(fixture.calls())
    session.tap("KEY_F9")
    ok, calls = fixture.wait_calls(lambda c: {("voxtype", "record start"), ("voxtype", "record stop")}
                                   <= set(c[before:]))
    check("F9 push-to-talk still works after the failed reload", ok, calls[before:])
    hypr.write_text(good)
    result = session.hyprctl("reload", timeout=60)
    check("with the config fixed, hyprctl reload succeeds again",
          result.returncode == 0 and result.stdout.strip() == "ok", (result.returncode, result.stdout))

sys.exit(check.summary())
