#!/usr/bin/env python3
"""
keyd_monitor.py -- Alt+Esc-TOGGLE mouse layer with full capslock LED
support (prompt/caplock_mouselayer.py), driving a uinput virtual mouse.

The mouse modifier is not held, it is TOGGLED -- and the toggle is gated
on Alt/AltGr, so Esc keeps working as a normal key:

    press Alt+Esc  -> mouse mode ON   (capslock LED on)
    press Alt+Esc  -> mouse mode OFF  (capslock LED off, everything released)
    Esc alone      -> types a real ESC (re-emitted, even in mouse mode)
    CapsLock       -> disabled entirely (empty L_CAPSLOCK layer)

`keyd listen` streams layer changes from the keyd daemon (one line each,
from keyd/src/daemon.c on_layer_change):

    +NAME   layer entered     (e.g. a `layer(NAME)` key pressed)
    -NAME   layer exited      (key released)
    /NAME   layout layer switched (current layout also sent at startup)

The toggle lives in the MONITOR, not in keyd: keyd.conf keeps
`esc = layer(L_MOUSE)` (a hold layer) and the listener converts its
events into Alt-gated toggle semantics (the modifier layers arrive as
plain `+alt` / `+altgr` listen lines tracked in VirtualMouse._mods):

    +L_MOUSE while alt/altgr down -> if already toggled on: turn OFF
                 (release everything, LED off, drop the MOUSE modifier);
                 else turn ON (LED on, set the MOUSE modifier)
    +L_MOUSE without alt          -> synthetic ESC press: bare Esc types
    -L_MOUSE while alt down       -> swallowed (the mode outlives the
                 physical keys; a pending synthetic ESC is flushed first)
    -L_MOUSE without alt          -> synthetic ESC release

Because keyd only keeps L_MOUSE active while Esc is physically held,
and every other mouse layer (L_left, L_BTN_LEFT, ...) fires from [main]
regardless, the monitor's own modifier tracking (VirtualMouse._mods) is
what drives mouse mode -- the swallowed -L_MOUSE costs nothing.

Bindings (keyd.conf):

    [main]
    esc         = layer(L_MOUSE)         # Alt+Esc: the mouse mode switch
    capslock    = layer(L_CAPSLOCK)      # empty layer: CapsLock disabled
    backslash   = layer(L_BTN_LEFT_HOLD) # left button toggle (click to hold)
    [           = layer(L_BTN_LEFT)      # left button  (tap = click)
    ]           = layer(L_BTN_RIGHT)     # right button
    f1 / f2     = layer(L_F_left/F_right)# click-arm on by default; F1/F2 click
    h/l/k/j     = layer(L_left/...)      # always swallowed, re-emitted below
    arrows      = layer(L_arrow_...)     # swallowed too: move in mode, else type
    u/i/o/p     = layer(L_scroll_...)    # scroll cluster

With mouse mode ON (toggled):

    [ held     -> left button down, release -> left button up (tap=click,
                  hold=drag)
    ] held     -> right button down/up
    \\         -> toggle: first press holds the left button down, the next
                  press releases it; the hold survives layer exit but is
                  released when mouse mode toggles OFF
    h/l/k/j    -> move the pointer (one step, then repeat while held)
    arrows     -> move the pointer with the same steps as h/l/k/j
    u/i/o/p    -> scroll left/down/up/right (one notch, then repeat)

Click-arm layer (independent of the mouse mode, ON by default):

    Alt+F1        -> toggle: disarm/arm F1/F2 as mouse buttons (starts armed)
    F1 (armed)    -> left button down while held, up on release (tap = click)
    F2 (armed)    -> right button down/up
    F1/F2 disarmed -> type plain F1/F2

With mouse mode OFF the swallowed keys re-emit their physical key
(MOUSE_KEYS): h/l/k/j/u/i/o/p type letters, arrows navigate as usual
(the desktop's own auto-repeat applies while held), [ ] type plain
brackets, \\ taps a plain backslash, and unarmed F1/F2 type themselves.

Each direction is its own repeat type, so holding two movement keys moves
diagonally. The step is chosen from the modifiers down at key down and
stays fixed for the whole hold:

    move key              -> step     (step_x / step_y)
    shift+move key        -> fast     (fast_step_x / fast_step_y)
    shift+control+move    -> fastest  (fastest_step_x / fastest_step_y)

Scrolling is emitted as REL_WHEEL_HI_RES / REL_HWHEEL_HI_RES (120 units =
one detent) so repeat ticks of half a detent scroll smoothly.

--- LED support -------------------------------------------------------------

The capslock LED mirrors the mouse-mode toggle state. The writing itself
lives in two C++ helpers -- caplock_led_on.cpp / caplock_led_off.cpp,
compiled by the launcher to bin/on / bin/off. toggle_caplock_led() simply
executes them. The helpers walk /sys/class/leds and write "1"/"0" to the
brightness file of every *::capslock LED (keyd's virtual keyboards and any
physical keyboard that accepts the write); the kernel additionally mirrors
the EV_LED events across all keyboards (input-leds.c), so the physical
capslock light follows the mode. keyd never emits a real capslock event
(CapsLock is remapped to the empty L_CAPSLOCK layer), so nothing else
fights for the LED.

Lifecycle: the LED is forced off at startup (a previous run that was
kill -9'd may have left it on), on at toggle-on, off at toggle-off, and
off in the exit path. Requires root for /sys/class/leds (the launcher
runs sudo).

Tunables live in mouse_key.yaml next to this script (or in the current
directory) and are read at startup through a small built-in YAML subset
reader, so PyYAML is not required:

    scroll:
      repeat_delay: 0.3       # seconds before the first repeat notch
      repeat_interval: 0.06   # seconds between repeat notches
      repeat_speed: 0.6       # detents per repeat tick (fractional = smooth)
      hi_res: 120             # hi-res units per detent
    move:
      step_x: 10              # move-key step in pixels (+y is down)
      step_y: 10
      fast_step_x: 39         # shift+move-key step
      fast_step_y: 39
      fastest_step_x: 333     # shift+control+move-key step
      fastest_step_y: 333
      repeat_delay: 0.3       # seconds before the first repeat step
      repeat_interval: 0.043  # seconds between repeat steps

move.fast_repeat_interval and move.fastest_repeat_interval are reserved:
movement uses a single repeater, and speed comes from the step size, not
from the repeat interval. Restart the monitor after editing the file.

When the listener exits (Ctrl-C, closed terminal, keyd stream dies) it
replaces /etc/keyd/default.conf with reset.conf and runs `keyd reload`, which
clears every layer -- keyd has no IPC call to release a held key.
That guarantees the vim keys are never left swallowed by a dead listener,
no action keeps repeating, and the capslock LED goes dark.
It also removes the bindings, so re-run keyd_monitor.sh to use the mode
again.

The same exit path also runs when the system is about to sleep, hibernate
or power off: a watchdog thread streams logind's PrepareForSleep /
PrepareForShutdown D-Bus signals through `gdbus monitor`; when one arrives
with "true" (transition starting, not the false resume) it resets the keyd
config DIRECTLY from the watchdog thread -- so the reset holds even if the
main thread is wedged in a uinput write when suspend hits -- and then
terminates the `keyd listen` stream so every layer is released and the LED
is killed before the box goes down. Nothing comes back toggled-on after a
wake. SIGTERM (systemd stop, session teardown at shutdown) is caught the
same way; SIGTERM would otherwise kill the process without running the
cleanup. The reset is idempotent (lock + flag) and main()'s finally calls
it once more, so no exit path can leave the bindings installed. If gdbus
is missing the watchdog reports it once and keeps running: Ctrl-C/SIGTERM
still clean up.

Access: the daemon socket /var/run/keyd.socket is root:keyd, creating
the virtual mouse needs /dev/uinput, and the LED writes need
/sys/class/leds, so either run with sudo or join the groups:

    sudo usermod -aG keyd,input $USER    # 'uinput' on some distros; re-login

Test the parser without the daemon or /dev/uinput (dry run, no events
sent, /sys untouched). The toggle only fires while alt is held, and a
plain `+L_MOUSE` (no alt) must do nothing:

    printf '+L_MOUSE\\n+alt\\n+L_MOUSE\\n+L_left\\n-L_left\\n+alt\\n+L_MOUSE\\n' \\
        | ./keyd_monitor.py --stdin

The sticky `\\` hold must come back released by the next toggle-off:

    printf '+alt\\n+L_MOUSE\\n+L_BTN_LEFT_HOLD\\n-L_BTN_LEFT_HOLD\\n+alt\\n+L_MOUSE\\n' \\
        | ./keyd_monitor.py --stdin
"""

import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from evdev import UInput, ecodes as e

ANSI = re.compile(r"\x1b\[[0-9;]*m")

# --- tunables loaded from mouse_key.yaml -----------------------------------
class YamlLoader:
    """Minimal YAML subset reader for mouse_key.yaml (no PyYAML).

    Nested `key: value` mappings by space indentation, '#' comments, and
    int/float/bool/string scalars. Tabs are rejected so mixed indentation
    cannot silently mis-nest.
    """

    def __init__(self, path):
        self.path = path
        self.root = {}
        self._stack = [(-1, self.root)]    # (indent, mapping) chain

    def load(self):
        with open(self.path, encoding="utf-8") as fh:
            for lineno, raw in enumerate(fh, 1):
                self._parse_line(lineno, raw.rstrip("\n"))
        return self.root

    def _parse_line(self, lineno, line):
        body = self._strip_comment(line).rstrip()
        if not body.strip():
            return
        lead = body[:len(body) - len(body.lstrip())]
        if "\t" in lead:
            raise ValueError(f"line {lineno}: indentation must use spaces")
        indent = len(lead)
        body = body.strip()
        key, sep, value = body.partition(":")
        if not sep or not key.strip():
            raise ValueError(f"line {lineno}: expected 'key: value'")
        key, value = key.strip(), value.strip().lower()
        key, value = key.strip(), value.strip()
        while self._stack and indent <= self._stack[-1][0]:
            self._stack.pop()
        if not self._stack:
            raise ValueError(f"line {lineno}: unexpected indentation")
        parent = self._stack[-1][1]
        if value:
            parent[key] = self._scalar(value)
        else:
            child = {}
            parent[key] = child
            self._stack.append((indent, child))

    @staticmethod
    def _strip_comment(text):
        """Drop an unquoted trailing '#' comment."""
        quote = None
        for i, ch in enumerate(text):
            if quote is not None:
                if ch == quote:
                    quote = None
            elif ch in "'\"":
                quote = ch
            elif ch == "#":
                return text[:i]
        return text

    @staticmethod
    def _scalar(text):
        """Coerce a YAML scalar: quoted string, bool, int, float, or plain text."""
        text = text.strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
            return text[1:-1]
        low = text.lower()
        if low in ("true", "false"):
            return low == "true"
        for cast in (int, float):
            try:
                return cast(text)
            except ValueError:
                pass
        return text


def _load_mouse_key():
    candidates = (
        "./mouse_key.yaml",               # launcher pushd's here
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "mouse_key.yaml"),
    )
    path = next((p for p in candidates if os.path.exists(p)), None)
    if path is None:
        raise SystemExit("cannot find mouse_key.yaml next to the script or "
                         f"in the current directory ({os.getcwd()})")
    try:
        return YamlLoader(path).load()
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot load {path}: {exc}")


def _need(mapping, key):
    try:
        return mapping[key]
    except KeyError:
        raise SystemExit(f"mouse_key.yaml: missing '{key}'")


CONFIG = _load_mouse_key()
_scroll = _need(CONFIG, "scroll")
_move = _need(CONFIG, "move")

# Hold-to-repeat timing for scroll (seconds).
SCROLL_REPEAT_DELAY = float(_need(_scroll, "repeat_delay"))
SCROLL_REPEAT_INTERVAL = float(_need(_scroll, "repeat_interval"))
SCROLL_REPEAT_SPEED = float(_need(_scroll, "repeat_speed"))

# Hi-res wheel unit: 120 units = one detent (REL_WHEEL_HI_RES convention).
HI_RES = int(_need(_scroll, "hi_res"))

# One-step pointer movement for the vim keys and the arrow keys (screen
# coordinates: +y is down). keyd emits L_left/.../L_arrow_left/... regardless
# of modifiers; shift/control are read from the modifier layer events and pick
# the step here. Arrow keys use the same step values as their vim twins.
DX = int(_need(_move, "step_x"))
DY = int(_need(_move, "step_y"))
DX_FAST = int(_need(_move, "fast_step_x"))
DY_FAST = int(_need(_move, "fast_step_y"))
DX_FASTEST = int(_need(_move, "fastest_step_x"))
DY_FASTEST = int(_need(_move, "fastest_step_y"))
MOVES = {
    "left":  (-DX, 0),
    "right": (+DX, 0),
    "down":  (0, +DY),
    "up":    (0, -DY),
    "arrow_left":  (-DX, 0),
    "arrow_right": (+DX, 0),
    "arrow_down":  (0, +DY),
    "arrow_up":    (0, -DY),
}
FAST_MOVES = {
    "left":  (-DX_FAST, 0),
    "right": (+DX_FAST, 0),
    "down":  (0, +DY_FAST),
    "up":    (0, -DY_FAST),
    "arrow_left":  (-DX_FAST, 0),
    "arrow_right": (+DX_FAST, 0),
    "arrow_down":  (0, +DY_FAST),
    "arrow_up":    (0, -DY_FAST),
}
FASTEST_MOVES = {
    "left":  (-DX_FASTEST, 0),
    "right": (+DX_FASTEST, 0),
    "down":  (0, +DY_FASTEST),
    "up":    (0, -DY_FASTEST),
    "arrow_left":  (-DX_FASTEST, 0),
    "arrow_right": (+DX_FASTEST, 0),
    "arrow_down":  (0, +DY_FASTEST),
    "arrow_up":    (0, -DY_FASTEST),
}

# Modifier layers `keyd listen` reports (without the L_ prefix), used to pick
# the step size at key down. MOUSE is the toggled mouse mode; it is tracked
# here too, but the +L_MOUSE/-L_MOUSE pair goes through the toggle machine
# in run() instead of a plain hold.
MOD_LAYERS = {"shift", "control", "MOUSE", "alt", "altgr"}

# Hold-to-repeat timing for pointer movement (seconds), same shape as scroll:
# one step on key down, then continuous movement while the key stays down.
MOVE_REPEAT_DELAY = float(_need(_move, "repeat_delay"))
MOVE_REPEAT_INTERVAL = float(_need(_move, "repeat_interval"))

# Physical key re-emitted for a swallowed layer when its gate mode is not
# toggled on, so the key types itself instead of driving the mouse (vim
# layout: k up, j down; u/i/o/p scroll; [ ] type as plain brackets;
# BTN_LEFT_HOLD (\) types a plain backslash outside mouse mode; F_left/
# F_right type plain F1/F2 until Alt+F1 arms them; arrow_* re-emit as the
# real arrow keys, so navigation keeps working when the mode is off).
MOUSE_KEYS = {
    "BTN_LEFT_HOLD":    e.KEY_BACKSLASH,
    "BTN_LEFT":         e.KEY_LEFTBRACE,
    "BTN_RIGHT":        e.KEY_RIGHTBRACE,
    "F_left":           e.KEY_F1,
    "F_right":          e.KEY_F2,
    "left":             e.KEY_H,
    "right":            e.KEY_L,
    "up":               e.KEY_K,
    "down":             e.KEY_J,
    "arrow_left":       e.KEY_LEFT,
    "arrow_right":      e.KEY_RIGHT,
    "arrow_up":         e.KEY_UP,
    "arrow_down":       e.KEY_DOWN,
    "scroll_left":      e.KEY_U,
    "scroll_right":     e.KEY_P,
    "scroll_up":        e.KEY_O,
    "scroll_down":      e.KEY_I,
}

# Physical key behind the L_MOUSE layer; the toggle only fires while Alt or
# AltGr is held (keyd.conf: esc = layer(L_MOUSE)). A bare esc (no Alt) is
# re-emitted as a synthetic ESC press/release by mouse_layer_down/up.
MOUSE_KEY = e.KEY_ESC

# Layers that hold a mouse button while their gate layer is active:
# BTN_LEFT/BTN_RIGHT while MOUSE_LAYER (Alt+Esc mode) is on, F_left/
# F_right while MOUSE_CLICK_LAYER (Alt+F1 armed) is on.
MOUSE_BUTTONS = {
    "BTN_LEFT": e.BTN_LEFT,
    "BTN_RIGHT": e.BTN_RIGHT,
    "F_left": e.BTN_LEFT,
    "F_right": e.BTN_RIGHT,
}

# F1's layer doubles as the click-arm switch: Alt+F1 toggles it (run()'s
# second toggle machine), and while it is armed every F1/F2 press is a
# momentary left/right button click (button_down's layer gate).
MOUSE_CLICK_LAYER = "F_left"

# Layers that keep scrolling while the key is held (the u/i/o/p cluster).
MOUSE_SCROLLS = {
    "scroll_left",
    "scroll_right",
    "scroll_up",
    "scroll_down",
}

# Layer bound to Esc (keyd.conf: esc = layer(L_MOUSE)), toggled ON and OFF
# by Alt+Esc in run(). While the monitor has it toggled on the vim keys move
# the pointer and scroll; otherwise the matching key is re-emitted. A bare
# esc hold (no Alt) types a real ESC via mouse_layer_down/up.
MOUSE_LAYER = "MOUSE"

# Layers currently held down (movement/click/scroll). The mouse modifier is
# tracked separately in VirtualMouse._mods, like shift/control.
active_layers: set[str] = set()

CAPABILITIES = {
    e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE,
               e.KEY_0, e.KEY_1, e.KEY_MINUS, e.KEY_EQUAL,
               e.KEY_BACKSLASH, e.KEY_LEFTBRACE, e.KEY_RIGHTBRACE,
               e.KEY_F1, e.KEY_F2, e.KEY_ESC, e.KEY_CAPSLOCK,
               e.KEY_H, e.KEY_L, e.KEY_K, e.KEY_J,
               e.KEY_U, e.KEY_I, e.KEY_O, e.KEY_P,
               e.KEY_LEFT, e.KEY_RIGHT, e.KEY_UP, e.KEY_DOWN],
    e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL,
               e.REL_WHEEL_HI_RES, e.REL_HWHEEL_HI_RES],
}


# --- capslock LED (mouse-mode indicator) ------------------------------------

# The LED is driven by two small C++ helpers: caplock_led_on.cpp and
# caplock_led_off.cpp, compiled by keyd_monitor.sh to bin/on and bin/off
# next to this script (the launcher copies them alongside the deployed
# monitor too). The helpers write brightness on every /sys/class/leds
# *::capslock device; this side only executes them.
LED_BIN_DIR = Path(__file__).resolve().parent / "bin"

# Set to False by --stdin dry runs so nothing is executed.
LED_ENABLED = True


def toggle_caplock_led(state):
    """Run bin/on (state True) or bin/off (state False). Returns the rc.

    The helpers need root for /sys/class/leds (the launcher runs the whole
    monitor with sudo); each LED write emits EV_LED, which the kernel
    mirrors across keyboards (input-leds), so the physical capslock light
    follows the mouse-mode toggle. A failing helper (rc 1: not root, keyd
    down) is reported on stderr and never aborts the monitor.
    """
    if not LED_ENABLED:
        print(f"[dry] capslock led {'on' if state else 'off'} "
              f"(bin/{'on' if state else 'off'})")
        return 0
    binary = LED_BIN_DIR / ("on" if state else "off")
    try:
        return subprocess.run([str(binary)], check=False).returncode
    except OSError as exc:
        print(f"cannot run capslock LED helper {binary}: {exc} "
              "(build it: g++ -O2 -o bin/on caplock_led_on.cpp && "
              "g++ -O2 -o bin/off caplock_led_off.cpp)",
              file=sys.stderr)
        return 1


# --- power-state watchdog (sleep / hibernate / shutdown) ---------------------

# systemd-logind announces every imminent power transition on the D-Bus
# system bus (org.freedesktop.login1.Manager on /org/freedesktop/login1):
#
#   PrepareForSleep(boolean)               true  = suspend/hibernate starting
#                                          false = resumed
#   PrepareForShutdown(boolean)            true  = power-off/reboot starting
#   PrepareForShutdownWithFlags(bool, ...) same first-arg semantics
#
# Sleeping with the mode toggled on would come back with swallowed vim
# keys, a stuck layer and a lit capslock LED, so on every "true" the
# watchdog FIRST resets the keyd config itself (reset_keyd_config():
# reset.conf over /etc/keyd/default.conf + keyd reload) -- that guarantee
# never rides on the main thread, which can be wedged in a uinput write
# when suspend hits -- THEN kills the `keyd listen` stream so run()'s
# finally releases all layers, stops the repeaters and turns the LED off.
# All callers are collapsed into one reload per process by a lock+flag.
#
# The signals are read by streaming `gdbus monitor` from a daemon thread,
# so no python D-Bus module is required (and sudo may use a different
# interpreter than the user's). Two gdbus output styles are parsed:
#
#   modern, one line:
#     /org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForSleep (true,)
#   older, header + indented args:
#     signal time=... path=/org/freedesktop/login1; ... member=PrepareForSleep
#        boolean true
#
# Only the first boolean counts: PrepareForSleep(false) is the resume, by
# which time this process is long gone anyway.

POWER_MEMBERS = ("PrepareForSleep", "PrepareForShutdown",
                 "PrepareForShutdownWithFlags")
_POWER_ONE_LINE = re.compile(
    r"\.(%s)\s*\((true|false)[,)]" % "|".join(POWER_MEMBERS))
_POWER_MEMBER_HDR = re.compile(
    r"member=(%s)\b" % "|".join(POWER_MEMBERS))
_POWER_BOOL_ARG = re.compile(r"^\s+boolean (true|false)\s*$")


class PowerWatchdog:
    """Call on_power_down() once when logind says the box is going down."""

    def __init__(self, on_power_down):
        self.on_power_down = on_power_down
        self._stop = threading.Event()
        self._proc = None
        self._fired = False
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="power-watchdog")

    def start(self):
        self._thread.start()
        return self

    def shutdown(self):
        self._stop.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()

    def _fire(self, member):
        if self._fired or self._stop.is_set():
            return
        self._fired = True
        print(f"[power] {member}: system going down, exiting cleanly "
              "(release layers, reset keyd config, LED off)",
              file=sys.stderr, flush=True)
        # Reset FIRST, from this thread: the keyd config must be blanked
        # even if the main thread never wakes again (a uinput write can
        # wedge when suspend hits), so the guarantee never rides on the
        # EOF -> run()'s finally chain. Idempotent: the chain still runs
        # the rest (release, repeaters, LED) and its reset call no-ops.
        
        # reset_keyd_config()
        try:
            self.on_power_down()
        except OSError:                 # keyd listen already dead: still out
            pass

    @staticmethod
    def parse_power_line(line, pending):
        """Feed one gdbus-monitor line: (new_pending, fired_member|None).

        Handles both output styles shown above; a non-first boolean (the
        extra flag of PrepareForShutdownWithFlags) is ignored, matching
        logind itself which keys the transition off its first argument.
        """
        m = _POWER_ONE_LINE.search(line)
        if m:
            return None, (m.group(1) if m.group(2) == "true" else None)
        m = _POWER_MEMBER_HDR.search(line)
        if m:
            return m.group(1), None
        if pending:
            m = _POWER_BOOL_ARG.match(line.rstrip("\n"))
            if m:
                return None, (pending if m.group(1) == "true" else None)
        return pending, None

    def _run(self):
        gdbus = shutil.which("gdbus")
        if gdbus is None:
            print("watchdog: gdbus not found; sleep/shutdown detection "
                  "disabled (Ctrl-C/SIGTERM still clean up)",
                  file=sys.stderr, flush=True)
            return
        pending = None
        try:
            self._proc = subprocess.Popen(
                [gdbus, "monitor", "--system",
                 "--dest", "org.freedesktop.login1",
                 "--object-path", "/org/freedesktop/login1"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            for line in self._proc.stdout:
                if self._stop.is_set():
                    return
                pending, fired = self.parse_power_line(line, pending)
                if fired:
                    self._fire(fired)
                    return
        except OSError as exc:
            print(f"watchdog: cannot run gdbus monitor: {exc}",
                  file=sys.stderr, flush=True)
        finally:
            self.shutdown()


def _sigterm_handler(signum, frame):
    """SIGTERM -> clean exit. Default disposition would tear the process
    down without run()'s finally, leaving keyd layers held and the LED on
    (this is how systemd stops units and tears down sessions, so it must
    reach the same cleanup as Ctrl-C)."""
    raise SystemExit(0)


# --- keyd config reset (idempotent, thread-safe) -----------------------------

# Blanking /etc/keyd/default.conf with reset.conf + `keyd reload` is the
# one action every exit path must guarantee before the machine sleeps or
# dies. The stream-EOF chain (watchdog/Ctrl-C -> run()'s finally) is the
# normal route, but the reset must not *depend* on that loop being alive:
# the watchdog thread runs it directly the moment logind signals the
# transition (the main thread can be wedged inside a uinput write when
# suspend hits), and main()'s finally calls it once more so paths that
# never reach run() -- UInput permission failure, SIGTERM before the
# stream loop -- still reset. The lock + flag collapse the three callers
# into exactly one reload per process, whoever arrives first.

_reset_lock = threading.Lock()
_reset_done = False


def reset_keyd_config():
    """Write reset.conf over /etc/keyd/default.conf and reload, once.

    Thread-safe and idempotent: the first caller (watchdog, run()'s
    finally, or main()'s finally) does the work under the lock; later
    callers return without a second `keyd reload`. Root is required for
    /etc/keyd (and already needed for /dev/uinput).
    """
    global _reset_done
    with _reset_lock:
        if _reset_done:
            return
        _reset_done = True
        candidates = (
            "./reset.conf",                       # launcher pushd's here
            os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "reset.conf"),
        )
        reset_conf = next((p for p in candidates if os.path.exists(p)), None)
        if reset_conf is None:
            print("cannot find reset.conf; leaving keyd config unchanged",
                  file=sys.stderr)
        else:
            try:
                # Equivalent to: cat ./reset.conf > /etc/keyd/default.conf
                with open(reset_conf, "rb") as src, \
                        open("/etc/keyd/default.conf", "wb") as dst:
                    dst.write(src.read())
            except OSError as exc:
                print(f"cannot write keyd reset config: {exc}",
                      file=sys.stderr)
        try:
            subprocess.run(
                ["keyd", "reload"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=2,          # never block an imminent shutdown on keyd
            )
        except subprocess.TimeoutExpired:
            print("keyd reload timed out (keyd may already be going down)",
                  file=sys.stderr)


def parse_line(line):
    """Return (kind, name) or None. kind: '+' enter, '-' exit, '/' layout.

    Names are the bare layer name (BTN_LEFT, scroll_up, left, MOUSE, ...) or a
    modifier layer (shift, control).
    """
    event = ANSI.sub("", line).strip()
    if not event or event[0] not in "+-/" or len(event) < 2:
        return None
    if event[1:] in MOD_LAYERS:              # +shift, -control, ...
        return event[0], event[1:]
    if "L_" not in event:
        return None
    # Raw event = +L_BTN_LEFT or +L_scroll_up (keyd names the layer L_<name>);
    # drop the sign and the "L_" prefix, keeping the bare name (BTN_LEFT, scroll_up).
    return event[0], event[3:]


class KEY_STATE(Enum):
    UP = "+"
    DOWN = "-"


class REPEAT_TYPE(Enum):
    SCROLL = "scroll"
    MOVE_UP = "move_up"
    MOVE_DOWN = "move_down"
    MOVE_LEFT = "move_left"
    MOVE_RIGHT = "move_right"
    MOVE_ARROW_UP = "move_arrow_up"
    MOVE_ARROW_DOWN = "move_arrow_down"
    MOVE_ARROW_LEFT = "move_arrow_left"
    MOVE_ARROW_RIGHT = "move_arrow_right"
    NONE = "none"

    @classmethod
    def from_name(cls, name):
        match name:
            case "left":  return cls.MOVE_LEFT
            case "right": return cls.MOVE_RIGHT
            case "down":  return cls.MOVE_DOWN
            case "up":    return cls.MOVE_UP
            # Arrows are separate physical keys: their own repeat types so
            # releasing arrow_left never cancels a held h (and vice versa).
            case "arrow_left":  return cls.MOVE_ARROW_LEFT
            case "arrow_right": return cls.MOVE_ARROW_RIGHT
            case "arrow_down":  return cls.MOVE_ARROW_DOWN
            case "arrow_up":    return cls.MOVE_ARROW_UP
            case _:       return cls.NONE


@dataclass
class REPEAT_EVENT:
    key_state: KEY_STATE
    type: REPEAT_TYPE
    callback: Callable[[], None]
    start_at: float = 0.0


class Repeater:
    """A message queue drained by one loop thread at a fixed interval.

    A DOWN event repeats every tick once its delay has elapsed. An UP event
    cancels every queued event of its own type that sits before it in the
    queue; events added after it (a fresh hold) are left alone.
    """

    def __init__(self, repeat_interval, ui):
        self.events: list[REPEAT_EVENT] = []
        self.repeat_interval = repeat_interval
        self._stop = threading.Event()
        self.thread = threading.Thread(
            target=self.thread_callback, daemon=True
        )
        self.ui = ui
        self._lock = threading.Lock()        # queue is shared by both threads

    def add_event(self, event: REPEAT_EVENT, delay=0.0):
        event.start_at = time.monotonic() + delay
        with self._lock:
            self.events.append(event)

    def thread_callback(self):
        while not self._stop.wait(self.repeat_interval):
            self.tick()

    def tick(self):
        now = time.monotonic()
        with self._lock:
            # Apply releases in order: drop the UP marker and every earlier
            # event of its type, keep anything queued after it.
            kept = []
            for ev in self.events:
                if ev.key_state == KEY_STATE.UP:
                    if ev.type != REPEAT_TYPE.NONE:
                        kept = [k for k in kept if k.type != ev.type]
                    continue
                kept.append(ev)
            self.events = kept
            due = [ev for ev in kept
                   if ev.type != REPEAT_TYPE.NONE and now >= ev.start_at]

        looped = False
        for ev in due:
            ev.callback()
            looped = True
        if looped:
            self.ui.syn()                    # one SYN for the whole tick

    def start(self):
        self.thread.start()

    def shutdown(self):
        self._stop.set()
        # Bounded wait so a tick already mid-write finishes before the
        # UInput context closes (threads are daemons: if a write ever
        # wedged, process exit reaps them regardless).
        if self.thread.is_alive():
            self.thread.join(timeout=1)
        # A thread that exits from a signalled wait() skips one final
        # tick, so the UP markers release_mouse_layer queued may never
        # have purged their DOWN events. The loop is dead -- those
        # entries can no longer fire, so drop them (tick() only holds
        # the lock for microseconds, never across callbacks).
        with self._lock:
            self.events.clear()


class ScrollRepeater(Repeater):
    def __init__(self, ui):
        super().__init__(SCROLL_REPEAT_INTERVAL, ui)


class MouseMoveRepeater(Repeater):
    def __init__(self, ui):
        super().__init__(MOVE_REPEAT_INTERVAL, ui)


class VirtualMouse:
    """Thin wrapper around one uinput virtual mouse device.

    Mouse mode is a TOGGLE here: MOUSE_LAYER sits in self._mods between the
    two Alt+Esc presses, and every mouse action keys off it.
    """

    def __init__(self, ui):
        self._ui = ui
        self.scroll_repeater = ScrollRepeater(ui)
        self.move_repeater = MouseMoveRepeater(ui)
        self.scroll_repeater.start()
        self.move_repeater.start()
        self._mods = set()                     # shift/control/alt/altgr/MOUSE
        self._mouse_keys_down = set()          # keys held as buttons or letters
        self._mouse_used = False               # anything driven during this mode
        self._mouse_layer_esc = False          # synthetic bare-esc press emitted

    def get_modifier(self): return self._mods
    def set_modifier(self, name, active):
        """Track a modifier layer so mouse actions pick the right behaviour."""
        if active:
            self._mods.add(name)
            if name == MOUSE_LAYER:
                self._mouse_used = False       # fresh mouse-mode on
        else:
            self._mods.discard(name)

    def _move_steps(self, name):
        if "shift" in self._mods:
            return FAST_MOVES[name]
        if "control" in self._mods:
            return FASTEST_MOVES[name]
        return MOVES[name]

    def _emit(self, ev_type, code, value):
        self._ui.write(ev_type, code, value)
        self._ui.syn()

    def _emit_no_syn(self, ev_type, code, value):
        self._ui.write(ev_type, code, value)

    def button_click_down(self, name, btn=e.BTN_LEFT):
        """Toggle the real button: first call presses, next releases.

        Special case for the BTN_LEFT_HOLD layer (keyd.conf: backslash):
        the layer exit deliberately does NOT undo this -- the hold outlives
        the key. Outside mouse mode the key types itself (a plain
        backslash tap) instead.
        A sticky hold is released when mouse mode toggles off
        (release_mouse_layer).
        """
        if MOUSE_LAYER in self._mods:
            self._mouse_used = True
            if name in self._mouse_keys_down:
                self._mouse_keys_down.discard(name)
                self._emit(e.EV_KEY, btn, 0)   # release
            else:
                self._mouse_keys_down.add(name)
                self._emit(e.EV_KEY, btn, 1)   # press
        else:
            if name in self._mouse_keys_down:
                self._mouse_keys_down.discard(name)
            self._emit(e.EV_KEY, MOUSE_KEYS[name], 1)   # tap the plain key
            self._emit(e.EV_KEY, MOUSE_KEYS[name], 0)

    def button_down(self, name, btn=e.BTN_LEFT, layer=MOUSE_LAYER):
        """Gate layer on: press the real button; otherwise type the key.

        layer=MOUSE_LAYER for the vim-mode click keys ([ ]), layer=
        MOUSE_CLICK_LAYER for F1/F2 (armed by Alt+F1).
        """
        if layer in self._mods:
            self._mouse_used = True
            self._emit(e.EV_KEY, btn, 1)   # press
        else:
            self._emit(e.EV_KEY, MOUSE_KEYS[name], 1)
            self._mouse_keys_down.add(name)

    def button_up(self, name, btn=e.BTN_LEFT):
        if name in self._mouse_keys_down:
            self._mouse_keys_down.discard(name)
            self._emit(e.EV_KEY, MOUSE_KEYS[name], 0)
        else:
            self._emit(e.EV_KEY, btn, 0)   # release

    def scroll(self, amount, horizontal=False):
        """amount is in detents; > 0 = up/right, amount < 0 = down/left.

        Fractional detents (e.g. SCROLL_REPEAT_SPEED = 0.6) go out only as
        hi-res events, so repeat scrolling stays smooth instead of being
        truncated to zero. No syn here: the repeater ticks one SYN per loop.
        """
        if horizontal:
            hi_wheel = e.REL_HWHEEL_HI_RES
        else:
            hi_wheel = e.REL_WHEEL_HI_RES
        self._emit_no_syn(e.EV_REL, hi_wheel, round(amount * HI_RES))

    def move(self, dx, dy):
        """Relative pointer move in pixels (+y is down). No syn (see scroll)."""
        if dx:
            self._emit_no_syn(e.EV_REL, e.REL_X, dx)
        if dy:
            self._emit_no_syn(e.EV_REL, e.REL_Y, dy)

    def scroll_hold(self, amount, horizontal=False, name=None):
        """One notch now, then keep scrolling until scroll_release(name).

        Without the mouse mode toggled on the key types itself instead
        (MOUSE_KEYS[name]), so u/i/o/p stay usable as letters.
        """
        if MOUSE_LAYER in self._mods:
            self._mouse_used = True
            self.scroll_release()
            self.scroll(amount, horizontal)
            self._ui.syn()
            self.scroll_repeater.add_event(
                REPEAT_EVENT(
                    KEY_STATE.DOWN,
                    REPEAT_TYPE.SCROLL,
                    lambda: self.scroll(amount * SCROLL_REPEAT_SPEED, horizontal),
                ),
                delay=SCROLL_REPEAT_DELAY,
            )
        else:
            # Plain letter: press and hold the real key, so the desktop's own
            # auto-repeat takes over. scroll_release(name) sends the key up.
            self._emit(e.EV_KEY, MOUSE_KEYS[name], 1)
            self._mouse_keys_down.add(name)

    def scroll_release(self, name=None):
        self.scroll_repeater.add_event(
            REPEAT_EVENT(KEY_STATE.UP, REPEAT_TYPE.SCROLL, lambda: None)
        )
        if name in self._mouse_keys_down:
            self._mouse_keys_down.discard(name)
            self._emit(e.EV_KEY, MOUSE_KEYS[name], 0)

    def move_hold(self, name):
        """Mouse mode on: move the pointer; otherwise emit the key itself.

        The step (normal/fast/fastest) is picked from the modifier layers
        down at key down and stays fixed for the whole hold. Each direction
        is its own REPEAT_TYPE, so holding two keys moves diagonally.
        """
        if MOUSE_LAYER in self._mods:
            self._mouse_used = True
            dx, dy = self._move_steps(name)
            self.move_release(name)
            self.move(dx, dy)
            self._ui.syn()
            self.move_repeater.add_event(
                REPEAT_EVENT(
                    KEY_STATE.DOWN,
                    REPEAT_TYPE.from_name(name),
                    lambda: self.move(dx, dy),
                ),
                delay=MOVE_REPEAT_DELAY,
            )
        else:
            # Plain key: press and hold the real letter, so the desktop's own
            # auto-repeat takes over. move_release() sends the key up.
            self._emit(e.EV_KEY, MOUSE_KEYS[name], 1)
            self._mouse_keys_down.add(name)

    def move_release(self, name):
        self.move_repeater.add_event(
            REPEAT_EVENT(KEY_STATE.UP, REPEAT_TYPE.from_name(name), lambda: None)
        )
        if name in self._mouse_keys_down:
            self._mouse_keys_down.discard(name)
            self._emit(e.EV_KEY, MOUSE_KEYS[name], 0)

    def move_release_all(self):
        for name in MOVES:
            self.move_release(name)

    # Re-emit a bare (no Alt) esc hold as a real ESC press, so the key that
    # carries the mouse layer still types. The flag makes the pair robust:
    # up only fires if down fired, and run()'s toggle machine flushes a
    # pending down if Alt arrives mid-press (else the ESC would stick down).
    def mouse_layer_down(self):
        if self._mouse_layer_esc:
            return
        self._mouse_layer_esc = True
        self._emit(e.EV_KEY, MOUSE_KEY, 1)

    def mouse_layer_up(self):
        if not self._mouse_layer_esc:
            return
        self._mouse_layer_esc = False
        self._emit(e.EV_KEY, MOUSE_KEY, 0)

    def release_mouse_layer(self):
        """End the mouse mode cleanly: stop repeats, exit held layers.

        Also releases a sticky BTN_LEFT_HOLD toggle: leaving the mouse mode
        with the left button held down would type/drag into the wrong place,
        so the hold does NOT survive the toggle-off (it still survives the
        L_BTN_LEFT_HOLD layer exit while the mode stays on).
        """
        self.scroll_release()
        self.move_release_all()
        for name in sorted(active_layers):
            on_layer_exit(self, name)
        active_layers.clear()
        if "BTN_LEFT_HOLD" in self._mouse_keys_down:
            self._mouse_keys_down.discard("BTN_LEFT_HOLD")
            self._emit(e.EV_KEY, e.BTN_LEFT, 0)   # release sticky hold

    def mouse_key_release(self):
        """Toggle-off path: the esc press that switches the mode never types.

        Kept for the pseudocode's API: it delegates to the full layer
        release. That esc press is *not* passed through -- with Alt it is
        the mouse-mode switch, and a bare esc is handled by
        mouse_layer_down/up instead.
        """
        self.release_mouse_layer()

    def close(self):
        self.scroll_repeater.shutdown()
        self.move_repeater.shutdown()

    def reset_keyd_layers(self):
        """Drop every layer/toggle by resetting the keyd config.

        Delegates to the idempotent module-level reset_keyd_config(): the
        watchdog thread (on a power event) and main()'s finally may have
        already run it -- the reset must not depend on this loop being
        alive -- and a repeat call is a deliberate no-op.
        """
        reset_keyd_config()


class DryRunMouse:
    """Stand-in for --stdin testing: prints instead of touching /dev/uinput."""

    def __init__(self):
        self._mods = set()
        self._mouse_keys_down = set()
        self._mouse_used = False
        self._mouse_layer_esc = False          # synthetic bare-esc press emitted

    def set_modifier(self, name, active):
        if active:
            self._mods.add(name)
            if name == MOUSE_LAYER:
                self._mouse_used = False
        else:
            self._mods.discard(name)
        print(f"[dry] modifier {name} {'on' if active else 'off'}")

    def get_modifier(self): return self._mods

    def button_click_down(self, name, btn=e.BTN_LEFT):
        if MOUSE_LAYER in self._mods:
            self._mouse_used = True
            if name in self._mouse_keys_down:
                self._mouse_keys_down.discard(name)
                print(f"[dry] button up (toggle off) btn={btn}")
            else:
                self._mouse_keys_down.add(name)
                print(f"[dry] button down (toggle on) btn={btn}")
        else:
            self._mouse_keys_down.discard(name)
            print(f"[dry] key {name} tap (code {MOUSE_KEYS[name]})")

    def button_down(self, name, btn=e.BTN_LEFT, layer=MOUSE_LAYER):
        if layer in self._mods:
            self._mouse_used = True
            print(f"[dry] button down btn={btn}")
        else:
            print(f"[dry] key {name} down (code {MOUSE_KEYS[name]})")
            self._mouse_keys_down.add(name)

    def button_up(self, name, btn=e.BTN_LEFT):
        if name in self._mouse_keys_down:
            self._mouse_keys_down.discard(name)
            print(f"[dry] key {name} up (code {MOUSE_KEYS[name]})")
        else:
            print(f"[dry] button up btn={btn}")

    def scroll(self, amount, horizontal=False):
        print(f"[dry] scroll {'HWHEEL' if horizontal else 'WHEEL'} {amount:+g}")

    def move(self, dx, dy):
        print(f"[dry] move REL_X {dx:+d} REL_Y {dy:+d}")

    def scroll_hold(self, amount, horizontal=False, name=None):
        if MOUSE_LAYER in self._mods:
            self._mouse_used = True
            print(f"[dry] scroll hold {'HWHEEL' if horizontal else 'WHEEL'} {amount:+g}")
        else:
            print(f"[dry] key {name} down (code {MOUSE_KEYS[name]})")
            self._mouse_keys_down.add(name)

    def scroll_release(self, name=None):
        print("[dry] scroll stop")
        if name in self._mouse_keys_down:
            self._mouse_keys_down.discard(name)
            print(f"[dry] key {name} up (code {MOUSE_KEYS[name]})")

    def move_hold(self, name):
        if MOUSE_LAYER in self._mods:
            self._mouse_used = True
            if "shift" in self._mods and "control" in self._mods:
                dx, dy = FASTEST_MOVES[name]
            elif "shift" in self._mods:
                dx, dy = FAST_MOVES[name]
            else:
                dx, dy = MOVES[name]
            print(f"[dry] move hold {name} REL_X {dx:+d} REL_Y {dy:+d}")
        else:
            print(f"[dry] key {name} down (code {MOUSE_KEYS[name]})")
            self._mouse_keys_down.add(name)

    def move_release(self, name):
        print(f"[dry] move stop {name}")
        if name in self._mouse_keys_down:
            self._mouse_keys_down.discard(name)
            print(f"[dry] key {name} up (code {MOUSE_KEYS[name]})")

    def move_release_all(self):
        print("[dry] move stop all")

    def release_mouse_layer(self):
        self.scroll_release()
        self.move_release_all()
        for name in sorted(active_layers):
            on_layer_exit(self, name)
        active_layers.clear()
        if "BTN_LEFT_HOLD" in self._mouse_keys_down:
            self._mouse_keys_down.discard("BTN_LEFT_HOLD")
            print("[dry] button up (sticky toggle off) btn=BTN_LEFT")

    def mouse_layer_down(self):
        if self._mouse_layer_esc:
            return
        self._mouse_layer_esc = True
        print("[dry] esc down (synthetic)")

    def mouse_layer_up(self):
        if not self._mouse_layer_esc:
            return
        self._mouse_layer_esc = False
        print("[dry] esc up (synthetic)")

    def mouse_key_release(self):
        print("[dry] esc release -> release mouse layer")
        self.release_mouse_layer()

    def reset_keyd_layers(self):
        print("[dry] cat reset.conf > /etc/keyd/default.conf + keyd reload")

    def close(self):
        pass


def on_layer_enter(mouse: VirtualMouse, name):
    """if/else dispatch -- one branch per binding. Returns a label or None."""
    if name == "BTN_LEFT":
        mouse.button_down(name, e.BTN_LEFT)
        return "left button down"
    elif name == "BTN_RIGHT":
        mouse.button_down(name, e.BTN_RIGHT)
        return "right button down"
    elif name == "F_left":
        # Gated on the Alt+F1 click-arm toggle, not on MOUSE_LAYER:
        # armed -> F1 press clicks the left button down; disarmed -> F1
        # types itself. (The Alt+F1 combo itself never reaches here:
        # run()'s toggle machine consumes it.)
        mouse.button_down(name, e.BTN_LEFT, MOUSE_CLICK_LAYER)
        return "f1 left button down" if MOUSE_CLICK_LAYER in mouse._mods \
            else "f1 typed"
    elif name == "F_right":
        mouse.button_down(name, e.BTN_RIGHT, MOUSE_CLICK_LAYER)
        return "f2 right button down" if MOUSE_CLICK_LAYER in mouse._mods \
            else "f2 typed"
    elif name == "BTN_LEFT_HOLD":
        # Special case: click once to hold the left button, click again to
        # release. on_layer_exit must not undo the toggle.
        mouse.button_click_down(name, e.BTN_LEFT)
        return "toggle left button down"
    elif name == "scroll_up":
        mouse.scroll_hold(1, name=name)           # wheel up
        return "scroll up (hold)"
    elif name == "scroll_down":
        mouse.scroll_hold(-1, name=name)          # wheel down
        return "scroll down (hold)"
    elif name == "scroll_left":
        mouse.scroll_hold(-1, horizontal=True, name=name)
        return "scroll left (hold)"              # negative = left
    elif name == "scroll_right":
        mouse.scroll_hold(1, horizontal=True, name=name)
        return "scroll right (hold)"             # positive = right
    elif name in MOVES:                           # movement key
        mouse.move_hold(name)
        return f"move {name} hold"
    elif name == MOUSE_LAYER:
        mouse.mouse_layer_down()
        return f"mouse layer down"
    return None


def on_layer_exit(mouse: VirtualMouse, name):
    """Release whatever a layer started (button up / stop scrolling / key up)."""
    btn = MOUSE_BUTTONS.get(name)
    if btn is not None:
        mouse.button_up(name, btn)
        # btn (not name) picks the label: BTN_LEFT/F_left share BTN_LEFT.
        return "left button up" if btn == e.BTN_LEFT else "right button up"
    if name in MOUSE_SCROLLS:
        mouse.scroll_release(name)
        return "scroll stop"
    if name in MOVES:
        mouse.move_release(name)
        return "move stop"
    if name == MOUSE_LAYER:
        mouse.mouse_layer_up()
        return "mouse layer up"
    return None


def run(source, mouse: VirtualMouse):
    """Drain keyd listen lines: Alt+Esc toggles mouse mode,
    Alt+F1 toggles the F1/F2 click-arm."""
    global active_layers                       # to modify global var
    active_layers = set()                      # layers currently down
    toggle_layers = set()                      # layers toggled ON (monitor-side)
    consumed_presses = set()                   # + swallowed, so is their -

    toggle_layers.add(MOUSE_CLICK_LAYER)        # F1/F2 click-arm: enabled by default
    mouse.set_modifier(MOUSE_CLICK_LAYER, True) # (first Alt+F1 press disarms)

    try:
        for line in source:
            print(f"[RAW] {line}", end="")
            ev = parse_line(line)
            if not ev:
                continue
            kind, name = ev

            alt_pressed = "alt" in mouse.get_modifier() \
                or "altgr" in mouse.get_modifier()

            # --- the mouse-mode toggle machine -----------------------------
            if name == MOUSE_LAYER:
                if alt_pressed:
                    if kind == "+":                # Esc + alt pressed
                        if MOUSE_LAYER in toggle_layers:
                            # Second press: toggle mouse mode OFF. Release every
                            # held action first so nothing keeps repeating.
                            toggle_caplock_led(False)
                            mouse.mouse_key_release()
                            toggle_layers.discard(MOUSE_LAYER)
                            mouse.set_modifier(MOUSE_LAYER, False)
                            print(f"[action] +{name} -> toggle off (led off)")
                        else:
                            # First press: toggle mouse mode ON.
                            toggle_caplock_led(True)
                            toggle_layers.add(MOUSE_LAYER)
                            mouse.set_modifier(MOUSE_LAYER, True)
                            print(f"[action] +{name} -> toggle on (led on)")
                    # kind == '-' (Esc released) is swallowed on purpose:
                    # the mode outlives the physical keys -- that IS the
                    # toggle. But a bare esc press may still be held with
                    # its synthetic ESC down (Alt arrived mid-press): flush
                    # it here, else the ESC sticks forever. mouse_layer_up()
                    # is a no-op when nothing was emitted.
                    mouse.mouse_layer_up()
                    continue
                else:
                    # Bare esc (no Alt): types a real ESC via the virtual
                    # device instead of touching the mouse mode.
                    if kind == "+": on_layer_enter(mouse, name)
                    else: on_layer_exit(mouse, name)
                    continue

            # --- the Alt+F1 click-arm toggle machine -----------------------
            if name == MOUSE_CLICK_LAYER:
                if kind == "+" and alt_pressed:
                    # Alt+F1 toggles the arm: while armed every plain
                    # F1/F2 press is a momentary left/right button click
                    # (on_layer_enter's gate), while disarmed they type
                    # themselves. The arm starts ON (run()'s init), so the
                    # first Alt+F1 disarms. No LED state involved.
                    if MOUSE_CLICK_LAYER in toggle_layers:
                        toggle_layers.discard(MOUSE_CLICK_LAYER)
                        mouse.set_modifier(MOUSE_CLICK_LAYER, False)
                        print(f"[action] +{name} -> clicks disarmed")
                    else:
                        toggle_layers.add(MOUSE_CLICK_LAYER)
                        mouse.set_modifier(MOUSE_CLICK_LAYER, True)
                        print(f"[action] +{name} -> clicks armed")
                    # Its paired - must be swallowed too: this F1 hold never
                    # entered the button path, and releasing it here could
                    # knock loose a sticky \ (BTN_LEFT_HOLD) press.
                    consumed_presses.add(name)
                    continue
                if kind == "-" and name in consumed_presses:
                    consumed_presses.discard(name)
                    continue
                # F1 without alt falls through to the normal layer dispatch:
                # armed -> button click, disarmed -> plain F1 typing.

            if name in MOD_LAYERS:             # shift/control/alt/altgr
                mouse.set_modifier(name, kind == "+")
                continue

            print(f"[layer] {kind}{name}")
            if MOUSE_LAYER in mouse._mods:     # event happened in mouse mode
                print(f"[mouselayer] {kind}{name}")

            if kind == "+":
                if name in active_layers:      # already down: keep it that way
                    continue
                action = on_layer_enter(mouse, name)
                if action:
                    active_layers.add(name)
                    print(f"[action] +{name} -> {action}")
                else:
                    print(f"[ignore] +{name}")
            elif kind == "-":
                active_layers.discard(name)
                action = on_layer_exit(mouse, name)
                if action:
                    print(f"[action] -{name} -> {action}")
            else:  # '/'
                print(f"[layout] {name}")
    finally:
        # Never leave a button stuck down, a letter key held, a repeater
        # running, or the capslock LED on when the stream dies.
        release = getattr(mouse, "release_mouse_layer", None)
        reset = getattr(mouse, "reset_keyd_layers", None)
        close = getattr(mouse, "close", None)
        if release is not None:
            release()
        if reset is not None:
            reset()
        # Clear keyd's layers unconditionally: a stuck button or repeating
        # scroll/move is worse than a redundant reload.
        if close is not None:
            close()
        toggle_caplock_led(False)


def main():
    global LED_ENABLED
    if "--stdin" in sys.argv:
        LED_ENABLED = False                  # dry run: never touch /sys
        run(sys.stdin, DryRunMouse())        # test mode: feed fake listen lines
        return

    # SIGTERM reaches us from `systemctl stop` / session teardown at
    # shutdown; exit like Ctrl-C so run()'s finally resets keyd instead
    # of the default handler killing the process with layers still held.
    signal.signal(signal.SIGTERM, _sigterm_handler)

    # Force the indicator off before anything else: a previous monitor that
    # died without cleanup may have left the capslock LED lit.
    toggle_caplock_led(False)

    proc = subprocess.Popen(
        ["keyd", "listen"],
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,                           # line-buffered
    )

    # About to sleep / hibernate / power off: logind's PrepareForSleep /
    # PrepareForShutdown(true) terminates `keyd listen`, and the EOF runs
    # the same cleanup as Ctrl-C (release layers, reset keyd config, LED
    # off) while the machine is still awake.
    watchdog = PowerWatchdog(proc.terminate).start()
    try:
        with UInput(CAPABILITIES, name="my-virtual-mouse") as ui:
            run(proc.stdout, VirtualMouse(ui))
    except PermissionError as exc:
        print(f"cannot create virtual mouse: {exc}\n"
              "hint: run with sudo, or join the 'input'/'uinput' group "
              "(sudo usermod -aG input $USER) and re-login",
              file=sys.stderr)
    except KeyboardInterrupt:
        pass
    finally:
        # Whatever the exit reason, the LED must not stay on.
        watchdog.shutdown()                  # stop the gdbus monitor stream
        # Last-line keyd reset for paths that never reached run()'s finally
        # (UInput permission failure, SIGTERM before the stream loop, a
        # wedged main thread the watchdog reset already covered).
        # Idempotent: no-op when the watchdog or run() reset it first.
        # reset_keyd_config()
        toggle_caplock_led(False)
        # Distinguish "we stopped it" from "keyd listen died on its own".
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
        elif proc.returncode != 0:
            print("hint: keyd listen exited early — check socket permission "
                  "(sudo, or usermod -aG keyd $USER and re-login)",
                  file=sys.stderr)


if __name__ == "__main__":
    main()
