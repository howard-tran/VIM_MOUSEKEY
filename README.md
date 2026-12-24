# About

A mouse emulator allow you to navigate mouse using the keyboard.
This project built on keyd default socket listener, support 2 main mode (2 folders):

+ `mouse_full`
  + Same Function-key click and scroll as `mouse_click`, plus an `Alt+Esc`-TOGGLE mouse layer on the vim keys with full capslock LED support: the LED mirrors the mode state. Esc alone still types ESC; CapsLock is disabled outright.
+ `mouse_click`
  + Click and scroll are handled by the Function keys. Pointer movement stays on your trackpad.

## Table of contents

- [How to use ?](#how-to-use-)
  - [`mouse_full`](#mouse_full)
  - [`mouse_click`](#mouse_click)  
- [Why i made this ?](#why-i-made-this-)
  - [Acceleration formula](#acceleration-formula)
  - [My new approach](#my-new-approach)
- [Requirements](#requirements)
  - [(Optional) Laptop keyboard toggle on mouse_mode config](#optional-config-disable-laptop-keyboard-while-mouse_mode-one)
- [Architecture](#architecture)
  - [File structure](#file-structure)
  - [Repeater](#repeater)
- [Mouse mode](#mouse-mode)
  - [`mouse_full` mode](#mouse_full-mode)
    - [Click and scroll](#click-and-scroll)
    - [The Alt+F1 click-arm](#the-altf1-click-arm)
    - [Pointer movement](#pointer-movement)
    - [Capslock LED](#capslock-led)
    - [Disable built-in keyboard](#disable-built-in-keyboard)
  - [`mouse_click` mode](#mouse_click-mode)  
- [Use CLIs](#useful-CLIs)
- [Testing the listener without keyd](#testing-the-listener-without-keyd)
- [Vibe coding specs](#vibe-coding-specs)

# How to use ?

Each mode has a launcher that installs its keyd config, restarts keyd, and runs the monitor with `sudo`. Stop the monitor with `Ctrl+C`. On exit it resets the keyd config, so no layer or held key is left behind.

`mouse_full` also exits (and resets) on its own when the system is about to sleep, hibernate or power off: it watches systemd-logind's `PrepareForSleep` / `PrepareForShutdown` D-Bus signals through `gdbus monitor` and `SIGTERM`, so the machine never wakes to swallowed keys or a lit capslock LED.

`mouse_full`'s launcher takes one option: `--DKB=on|off` (default `off`) — `on` also disables the laptop's built-in keyboard (see [Disable built-in keyboard](#disable-built-in-keyboard)).

## `mouse_full`

Keyboard layout
![](./docs/mouse_keys.svg)

```sh
# Default keyd hook
sudo ./mouse_full/setup_keyd_hook.sh

sudo ./mouse_full/keyd_monitor.sh
sudo ./mouse_full/keyd_monitor.sh --DKB=on    # + disable the built-in keyboard

# (Optional) Disable the built in touchpad tapping
./toggle_touchpad_off.sh

# (Optional) Enable the touchpad again
./toggle_touchpad_on.sh
```

Everything from `mouse_click`, plus pointer movement: `Alt+Esc` TOGGLES the mouse mode (no holding) on the vim and arrow keys, and the capslock LED shows the state.

| Key | Action |
|-----|--------|
| `Alt+Esc` (press) | Toggle mouse mode ON — capslock LED lights |
| `Alt+Esc` (press again) | Toggle OFF — LED off, every hold/repeat released |
| `Esc` alone | Types a real `Esc` (the listener re-emits it, even while mouse mode is on) |
| `CapsLock` | Nothing — mapped to an empty layer, never caps-locks |
| `h` / `l` / `k` / `j` (mode on) | Move pointer, repeats while held (`k` up, `j` down) |
| `arrows` (mode on) | Move pointer with the same steps as the vim keys |
| `u` / `i` / `o` / `p` (mode on) | Scroll left / down / up / right, repeats while held |
| `[` / `]` (mode on) | Left / right button — click on tap, drag while held |
| `\` (mode on) | Toggle the left button held down / released |
| `Alt+F1` (any time) | Toggle the click-arm (armed by default): armed, plain `F1`/`F2` = momentary left / right click; disarmed, they type themselves |
| those keys (mode off) | Type themselves — letters, arrows navigate, `[`/`]`, `\` |

Two movement keys held together move diagonally. The step is picked from the modifiers held at key down (`Shift` = fast, `Shift+Ctrl` = fastest) and stays fixed for that hold.

## `mouse_click`

```sh
sudo ./mouse_click/keyd_monitor.sh
```

Click and scroll on the Function keys; pointer movement stays on your trackpad.

| Key | Action |
|-----|--------|
| `F1` | Left button - click on tap, drag while held |
| `F2` | Right button - click on tap, drag while held |
| `F3` | Scroll down - one notch, repeats while held |
| `F4` | Scroll up - one notch, repeats while held |
| `Shift+F3` | Scroll right, repeats while held |
| `Shift+F4` | Scroll left, repeats while held |

# Requirements

+ Linux with [`keyd`](https://github.com/rvaiya/keyd) installed and running.
+ Python 3 (the monitor uses `match`) and `python-evdev`.
+ Permission to read `/var/run/keyd.socket`, create `/dev/uinput` devices, and write `/etc/keyd/default.conf`. The launchers run the monitor with `sudo`
  + Otherwise join the groups once and re-login:
  ```sh
  sudo usermod -aG keyd,input $USER    # 'uinput' on some distros
  ```
+ Disable adaptive acceleration profile
  + <img src="./docs/image.png" width=600>
  <!-- + ![alt text](./docs/image.png) -->

## Setup keyd reset hook

Setup the hook that manages the keyboard around sleep, and resets the keyd config on shutdown/restart
```sh
sudo ./mouse_full/setup_keyd_hook.sh
```

The sleep hook does two things:
+ **pre** (before suspend): disables the built-in keyboard — simply stops keyd (releasing its grab so the raw device shows up in X) and `xinput disable`s it.
+ **post** (after resume): enables it again — runs `/usr/local/sbin/reset-keyd-config` (blank `reset.conf` + capslock LED off + `xinput enable`).

The default python listener will reset the keyd conf by itself. However if the program somehow do not end gracefully then we implement another safety layer on top.

Messing with keyd is actually quite scary you know, in this project if the python listener is not running then the keyboard will not work properly. Keyd grasps all the device so any keyboard you plugin into your computer won't work properly even if you on the CLI mode without the desktop!. Only way to reset keyd in this case is booting to another linux distro through USB. So another safety layer is a must for less technical person, in case something go wrong to close and re-open the lid.

## (OPTIONAL) Setup: disable touchpad tapping

We have F1/F2 so don't need tapping anymore.

```sh
./mouse_full/toggle_touchpad_off.sh
```
## (OPTIONAL) Setup: disable laptop keyboard while `mouse_mode` one

```sh
./mouse_full/keyd_monitor.sh --DKB=on
```

# Why i made this ?

I get lots of thing done using vim back then in college. Vim is cool but in professional work my stack have to be expanded, i need to use many tools to get the things done. Vim help me focus because i do not have to look at cursor all the time, but learning too much shortcuts + aesthetic setup also narrow me down to only using 1 tool. The balance of both word: mouse key.

## Acceleration formula

The default mouse key on OS move based on gradual acceleration. The longer your hold the faster the speed. The lenovo trackpoint offer similiar mechanism, the harder you press the faster pointer move.

The acceleration formula on XFCE desktop
```py
accel_delay = 3       # 3ms
repeat_interval = 11  # 11ms
accel_time = 43       # 43ms
max_speed = 43        # 43px / sec
accel_profile = 0     # curve

accel_base    = 1     # default
ev_start      = time.monotonic() # now
accel_factor  = 1 + (accel_profile / 1000)

def step_left(mouse):
  now = time.monotonic()
  step_count = (now - ev_start) // repeat_interval
  step = accel_base * (max_speed / accel_time) * (step_count ** accel_factor)
  return min(step, maxspeed)

x -= step_left(mouse)

```

Formula analysis
```
==========
accel_factor  = 1 + (accel_profile / 1000)
r = step_count ** accel_factor

Suppose step_count = 2
if accel_profile = -100  -> r ~ 1.8    -> Increase speed more gradually
if accel_profile = 0     -> r = 2      -> Increase speed by step precisely
if accel_profile = 100   -> r ~ 2.14   -> Increase speed more aggressively

==========
r = max_speed / accel_time
-> accel_time < max_speed   -> r > 1  -> Quicker to achieve max_speed
-> accel_time > max_speed   -> r < 1  -> Slower to achieve max_speed
-> accel_time = max_speed   -> r = 1  -> Linear acceleration

==========
If i want longer gradual mouse move speed
-> increase {accel_time, max_speed} on accel_time == max_speed
-> set accel_profile within [-500, -100]

If i want aggressive mouse move speed
-> decrease {accel_time, max_speed} on accel_time == max_speed
-> set accel_profile within [100, 500]
```

## My new approach

The acceleration formula is beautiful dynamically but in practical use it has too much movement, which do not align with my 1st purpose trying to reduce movement navigating through my desktop environment.
My approach: repeat move at the same pace, use modifier key (ctrl, shift) to increase the pace.

# Architecture

`keyd` is a well known virtual keyboard daemon for Linux, the best alternative to Windows' AutoHotkey. When `keyd` is installed your system has a new virtual keyboard device. This project uses `keyd` only to define layers, then listens for layer changes from the `keyd listen` process:

![Architecture: keyd.conf → keyd daemon → keyd_monitor.py → virtual mouse, with keyd reload on exit](docs/architecture.svg)

The keyd config maps keys to named layers (`layer(L_F1)`, `layer(L_MOUSE)`, ...), but leaves every layer body empty. The Python monitor reads the `+NAME` / `-NAME` enter/exit lines from `keyd listen` and translates them into evdev events on one virtual mouse, so no `xdotool` is needed.

## File structure

+ `keyd.conf` - key bindings installed at `/etc/keyd/default.conf`.
+ `mouse_key.yaml` - tunables, loaded at startup by a small built-in YAML subset reader (no PyYAML).
+ `reset.conf` - a blank keyd config. On exit the monitor writes it over `/etc/keyd/default.conf` and runs `keyd reload`, so no layer can be left held (and the arrow keys swallowed) by a dead listener.
+ `keyd_monitor.py` - the listener described below. Also runs a watchdog thread on logind's power-transition signals: `PrepareForSleep(true)` / `PrepareForShutdown(true)` resets the keyd config directly from the watchdog thread — the guarantee never depends on the main loop still running — then terminates the `keyd listen` stream so the normal cleanup path (release layers, stop repeaters, LED off) completes; a `SIGTERM` handler reaches it the same way. The reset is idempotent (exactly one `keyd reload` per process) and `main()`'s finally repeats it on every exit path, so no route — including a `UInput` permission failure before the loop ever started — can leave the bindings installed.
+ `keyd_monitor.sh` - installs `keyd.conf`, restarts keyd, and runs the monitor with `sudo`.
+ `caplock_led_on.cpp` / `caplock_led_off.cpp` - capslock LED helpers, compiled by the launcher to `bin/on` / `bin/off` and executed by the monitor (`mouse_full` only).

## Repeater

Repeat behaviour (scroll, and pointer movement in `mouse_full`) is driven by `Repeater` objects: each one is a message queue drained by its own loop thread at a fixed interval. A `DOWN` event repeats on every tick once its delay has elapsed; an `UP` event cancels the matching events queued before it, while a new hold queued after it keeps running. Both modes emit one `SYN` per tick for everything they wrote.

An example of a repeater move the mouse diagonally.

![Diagonal movement through one repeater: two DOWN events share a queue, each tick emits REL_X and REL_Y with one SYN, and an UP drops only its own direction](docs/repeater-diagonal.svg)

## Keyboard toggle

I prefer using external keyboard putting on a laptop. So how to disable the keyboard while on the mouse mode ?

Keyd layer in low level system

![The keyboard input path: keyboard → evdev → keyd → libinput → X server → desktop. With [ids] * keyd grasps the device with EVIOCGRAB and the X server never sees the raw keyboard; excluding it (-0001:0001) releases the grab, raw events bypass keyd and xinput disable drops the device at the X server](docs/input-stack.svg)

+ If you exclude your device in keyd conf the device goes back to the normal desktop input path — the X server sees the raw device again and `xinput` can toggle it per-device.
+ If you have a keyd conf with `[ids] *` like `reset.conf` keyd will grasp that keyboard with EVIOCGRAB, the X server never sees it as a slave device, and `xinput` has nothing to disable.

From that mechanism i can implement a cool toggle strategy, to disable the laptop keyboard while `mouse_mode` is on.
1. Exclude the laptop keyboard in the **installed** `keyd.conf` so keyd releases its grab.
2. `xinput disable` the built-in device — the X server drops its events before any app sees them.

`keyd.conf`
```conf
[ids]

*

-0001:0001

[main]

```

The `0001:0001` always a built in laptop keyboard on nearly all linux system. The exclusion must be installed (and keyd restarted) first then while keyd grab other devices excluding the laptop keyboard the X server can dsiable this device.

The manual toggle, once keyd excludes the device:

```sh
xinput disable "$(xinput list --id "AT Translated Set 2 keyboard")"
```

# Mouse mode

## `mouse_click` mode

| Key | Action |
|-----|--------|
| `F1` | Left button - held while the key is held, released on key up |
| `F2` | Right button - held while the key is held, released on key up |
| `F3` | Scroll down - one notch on press, repeats while held |
| `F4` | Scroll up - one notch on press, repeats while held |
| `Shift+F3` | Scroll right - repeats while held |
| `Shift+F4` | Scroll left - repeats while held |

Because button down/up follow the layer enter/exit, a quick tap is a normal click and holding the key drags (select text, move windows, ...).

This mode has an unexpected functionality on KDE Plasma: while the mouse is moving, you can't scroll. This is a great feature to save your attention. This behaviour happens because each mouse event comes from a different device: `keyd` does not support mapping mouse move events. The behavior depends on how your desktop handles the OS and its input stack.

Difference mouse event source: `sudo libinput debug-events`
```
sudo libinput debug-events
event4   POINTER_MOTION          +0.131s         0.88/ -1.76 ( +1.00/ -2.00)
event4   POINTER_MOTION          +0.138s         0.00/ -0.88 ( +0.00/ -1.00)
event4   POINTER_MOTION          +0.145s         0.00/ -1.76 ( +0.00/ -2.00)
event4   POINTER_MOTION          +0.152s         0.88/ -0.88 ( +1.00/ -1.00)
event4   POINTER_MOTION          +0.167s         0.00/ -0.88 ( +0.00/ -1.00)
event4   POINTER_MOTION          +0.188s         0.85/ -0.85 ( +1.00/ -1.00)
event4   POINTER_MOTION          +0.224s         0.00/ -0.67 ( +0.00/ -1.00)
event22  POINTER_SCROLL_WHEEL    +0.937s       vert 15.00/120.0* horiz 0.00/0.0 (wheel)
event22  POINTER_SCROLL_WHEEL    +2.882s       vert 15.00/120.0* horiz 0.00/0.0 (wheel)
```

Timings and scroll speed live in `mouse_click/mouse_key.yaml`; the file is commented inline.

## `mouse_full` mode

Same click and scroll idea as `mouse_click`, plus pointer movement — but the mouse mode is an `Alt+Esc` TOGGLE with capslock LED feedback.

### The toggle machine

The toggle lives mainly in the MONITOR, not in keyd: `keyd.conf` binds `esc = layer(L_MOUSE)` (a hold layer), and the listener converts its events into toggle semantics — gated on Alt (or AltGr) being held, which keyd reports as plain `+alt` modifier lines the monitor tracks:

```
+L_MOUSE while alt/altgr down ->  already toggled on? turn OFF (release everything, LED off, drop the MOUSE modifier) : turn ON (LED on, set the MOUSE modifier)
+L_MOUSE without alt          ->  a synthetic ESC press is emitted: Esc alone still types, even in mouse mode
-L_MOUSE while alt down       ->  swallowed: the mode outlives the physical keys -- that IS the toggle (a pending synthetic ESC is released first, so it can never stick)
-L_MOUSE without alt          ->  the synthetic ESC release is emitted
```

keyd only keeps `L_MOUSE` active while `Esc` is physically held, while every other mouse layer (`L_left`, `L_BTN_LEFT`, ...) fires from `[main]` regardless. The monitor's own modifier tracking (`VirtualMouse._mods`) is what decides the other mouse layers' behaviour, so the swallowed `-L_MOUSE` (alt path) is all it takes to turn the hold into a toggle. And because the esc press also carries the ESC key itself (re-emitted whenever alt is not gating), nothing is lost by binding the mode to it. CapsLock meanwhile sits in the empty `L_CAPSLOCK` layer: it never types and can never flip the real caps-lock state, which keeps the LED free to mirror the mouse mode.

When the mode toggles OFF: all held layers exit, both repeaters stop, and a sticky `\` left-button hold is released too (it survives its own key but not the mode).

### The Alt+F1 click-arm

A second, independent toggle machine: `F1`'s layer (`L_F_left`) click-arm switch, **armed by default at start**, toggled with `Alt+F1` (AltGr counts) — so the first `Alt+F1` disarms, the next re-arms. While armed every plain `F1`/`F2` press is a momentary left/right button click (button down while held, up on release - tap = click, hold = drag). While unarmed, the keys type plain `F1`/`F2`. The arm consumes its own `+L_F_left` press *and* its paired `-L_F_left` release, so arming never leaks a stray button-up onto a sticky `\` hold. It has no LED and works independently of the mouse mode.

Why another toggle machine ? sometimes i need to work on diagram i prefer to use my laptop touchpad for moving the mouse and scrolling while the keyboard for mouse button. I don't use mac so a window laptop touchpad do not offer great quality, the moving sensor often work but the tap often interfere with electric noise making the click jittering. Also this give someone who's not familiar with vim a minimal setup to start navigating without a mouse. Also when you need extra speed you'll need this mode.

### Click and scroll

| Key (mode on) | Action |
|---------------|--------|
| `[` | Left button - held while the key is held, released on key up |
| `]` | Right button - held while the key is held, released on key up |
| `\` | Toggle the left button: press holds it, press again releases; released when the mode toggles off |
| `u` / `i` / `o` / `p` | Scroll left / down / up / right - repeats while held |

While the click-arm is armed (the default, mode-independent), `F1`/`F2` also act as momentary left/right buttons; `Alt+F1` disarms and they type F1/F2.

### Pointer movement

The vim keys and the arrow keys are always swallowed by keyd and handed to the listener. While the mode is toggled on (the `L_MOUSE` layer), they move the pointer instead of typing / navigating:

| Key | Movement |
|-----|----------|
| `h` / `Left` | `x - dx` |
| `l` / `Right` | `x + dx` |
| `j` / `Down` | `y + dy` |
| `k` / `Up` | `y - dy` |

One step is sent on key down, then the movement repeats after a short delay while the key stays down. Holding two direction keys moves diagonally: each direction is its own repeat type, so their repeats run together. Arrows have repeat types of their own, so releasing `←` never cancels a held `h` (same direction, different keys).

With the mode off, the listener re-emits the matching key, so typing behaves as usual and the arrow keys navigate as if keyd were not there (the desktop's own auto-repeat applies while a key is held); `[`/`]` type as plain brackets and `\` types a plain backslash (unarmed `F1`/`F2` type themselves too).

The step size is chosen from the modifier layers that are down at key down and stays fixed for the whole hold (press again to change speed):

| Modifiers at key down | Step |
|-----------------------|------|
| none | `step_x` / `step_y` |
| `Shift` | `fast_step_x` / `fast_step_y` |
| `Ctrl` (with or without `Shift`) | `fastest_step_x` / `fastest_step_y` |

Step sizes and repeat timings live in `mouse_full/mouse_key.yaml` alongside the same `scroll` block; the file is commented inline.

### Capslock LED

The capslock LED mirrors the toggle state. The writing itself lives in two C++ helpers — `caplock_led_on.cpp` / `caplock_led_off.cpp` — which the launcher compiles to `bin/on` and `bin/off`; the Python `toggle_caplock_led()` just executes them. The helpers walk `/sys/class/leds` and write `1`/`0` to the `brightness` of every `*::capslock` LED (keyd's virtual keyboards plus any physical keyboard that accepts the write). The kernel also mirrors the `EV_LED` events across all keyboards (input-leds), so the physical keyboard's light follows. `keyd` never emits a real capslock event (`CapsLock` is remapped to the empty `L_CAPSLOCK` layer), so nothing else fights for the LED.

Full lifecycle: LED forced off at startup (a `kill -9`'d previous run may have left it on), on at toggle-on, off at toggle-off, off again in the exit path.

A missing or failing helper (rc 1) is reported on stderr and never aborts the monitor.

Writing `/sys/class/leds` needs root — the launcher already runs `sudo` (the deployment copy also installs `bin/{on,off}` next to `/usr/local/bin/keyd_monitor.py`, where the monitor looks for them).

### Why Alt+Esc instead of bare Esc ?

`Esc` has to keep working as `Esc`: a bare press types a real ESC (the listener re-emits it, in mouse mode too), so the mode toggle needs a modifier gate — `Alt+Esc` / `AltGr+Esc` toggles, plain `Esc` types. Binding the toggle to `CapsLock` instead would have made the whole key dead; now `CapsLock` is bound to the empty `L_CAPSLOCK` layer on purpose, and its LED — freed from any caps-lock state — is reused as the mouse-mode indicator. One extra quirk from the old design survives: a code-driven capslock LED would otherwise only resync when the keyboard expects it, so every LED flip rides on a real keypress.

### Disable built-in keyboard

`./mouse_full/keyd_monitor.sh --DKB=on` disables the laptop's built-in keyboard so only the external keyboard is used. It does two things:

+ Uncomments `-0001:0001` in the **installed** `/etc/keyd/default.conf` (the repo `keyd.conf` keeps `# -0001:0001`) and restarts keyd — keyd stops EVIOCGRAB-ing the built-in device, so the X server sees it as its own slave again.
+ Runs `xinput disable` on `AT Translated Set 2 keyboard` (with one retry for the hotplug lag after keyd releases it) — the X server drops the device's events before any client sees them.

`--DKB=off` (also the default with no argument) reverses it: a best-effort `xinput enable` while the device is still visible, then installs the config with the exclusion commented so keyd grabs and translates the built-in again.

Caveats: nothing is persisted. An X server restart brings the keyboard back until the launcher runs again (the keyd exclusion survives). On Wayland there is no X server to talk to — the script warns and the keyd half still applies. The previous udev-rule mechanism is unused; if you ran an older version, remove any leftover rule once:

```sh
sudo rm -f /etc/udev/rules.d/a7f3c92e-disable-internal-keyboard.rules /etc/udev/rules.d/99-disable-internal-keyboard.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```

# Testing the listener without keyd

`--stdin` feeds fake `keyd listen` lines through the same parser and dispatch with a dry-run mouse that prints instead of touching `/dev/uinput`

```sh
printf '+L_F1\n-L_F1\n+L_S_F3\n' | ./mouse_click/keyd_monitor.py --stdin
```

For `mouse_full`, the toggle machine runs in dry mode (LED lines print as `[dry]`, `/sys` is untouched). The toggle only fires on `+L_MOUSE` while `alt` is held — a bare `+L_MOUSE`/`-L_MOUSE` pair instead prints a synthetic `esc down/up` (plain Esc still types) — and the second gated press toggles off:

```sh
printf '+L_MOUSE\n+alt\n+L_MOUSE\n+L_left\n-L_left\n+alt\n+L_MOUSE\n' \
  | ./mouse_full/keyd_monitor.py --stdin
```

The sticky `\` hold must come back released by the toggle-off:

```sh
printf '+alt\n+L_MOUSE\n+L_BTN_LEFT_HOLD\n-L_BTN_LEFT_HOLD\n+alt\n+L_MOUSE\n' \
  | ./mouse_full/keyd_monitor.py --stdin
```

To check the type-through behaviour, omit `+L_MOUSE`:

```sh
printf '+L_left\n-L_left\n' \
  | ./mouse_full/keyd_monitor.py --stdin
```

# Useful CLIs

```sh
keyd monitor # monitor all the key
keyd listen # only monitor the keyd conf
libinput debug-events # debug event
```

# Vibe coding specs

| Spec | Value |
|------|-------|
| Agent | `claude-code` |
| Model | `deepseek-v4.1-flash` |
| Provider | OpenCode |
| Cost | 2.54$ |
| Prompts | `prompt/` |