#!/usr/bin/env bash

# The vim mouse-key layer, Alt+Esc-TOGGLE edition

# Alt+Esc   -> TOGGLE mouse mode: press once for mouse mode ON (capslock
#              LED lights), press again for OFF (LED off, everything
#              released). AltGr counts as Alt. Esc alone still types a
#              real ESC (the listener re-emits it, even in mouse mode).
#              CapsLock is disabled: mapped to an empty layer, it never
#              types and never caps-locks.
# \         -> in mouse mode: left button toggle (first press holds it
#              down, next press releases it; survives key and layer exit,
#              released when mouse mode toggles off)
#              outside mouse mode: types a plain backslash
# [         -> left button  (held -> down, released -> up; tap = click)
# ]         -> right button (tap = click, hold = drag)
# Alt+F1    -> TOGGLE click-arm (armed by default at start, so the first
#              Alt+F1 disarms): while armed, plain F1/F2 presses are
#              momentary left/right button clicks; while disarmed, F1/F2
#              type themselves
#
# Vim navigation keys (always passed to the listener):
# mode on  -> h/l/k/j and the arrow keys move the pointer
#             (shift = fast, shift+control = fastest)
#             u/i/o/p scroll left/down/right/up (repeat while held)
# mode off -> the matching key is re-emitted (h/l/k/j/u/i/o/p type
#             normally, arrows navigate as usual, [ ] type plain
#             brackets, \ types a plain backslash)

# Mouse events are emitted through evdev /dev/uinput (no xdotool),
# which is why the monitor runs as root here. The capslock LED mirrors
# the toggle state by executing two compiled helpers, bin/on and bin/off,
# built below from caplock_led_on.cpp / caplock_led_off.cpp; they write
# the brightness of every /sys/class/leds *::capslock device, and the
# kernel mirrors the LED state across keyboards.

# Options:
#   --DKB=on   Disable the built-in keyboard at the X11 level: uncomment the
#              "-0001:0001" exclusion in the INSTALLED copy of keyd.conf (so
#              keyd stops EVIOCGRAB-ing it and X sees the raw device), then
#              `xinput disable` that device. (./keyd.conf keeps it commented.)
#   --DKB=off  (default) Keep the built-in keyboard: xinput enable + install
#              keyd.conf with the exclusion commented (keyd grabs it again).
#
# The toggle is instant and nothing is persisted. Caveat: the xinput state is
# session-scoped -- an X server restart brings the keyboard back until the
# launcher runs again (the keyd exclusion survives). The old udev mechanism
# (disable_builtin.rules) is unused now; remove any installed copy once:
#   sudo rm -f /etc/udev/rules.d/a7f3c92e-disable-internal-keyboard.rules
#   sudo udevadm control --reload-rules && sudo udevadm trigger

DKB="off"
for arg in "$@"; do
    case "$arg" in
        --DKB=on)  DKB="on"  ;;
        --DKB=off) DKB="off" ;;
        -h|--help) echo "usage: $0 [--DKB=on|off]"; exit 0 ;;
        *) echo "usage: $0 [--DKB=on|off]" >&2; exit 1 ;;
    esac
done

set -euo pipefail
sudo -v

pushd "$(dirname "${BASH_SOURCE[0]}")" > /dev/null

# Build the capslock LED helpers the monitor executes (bin/on, bin/off).
mkdir -p ./bin
g++ -O2 -Wall -std=c++17 -o ./bin/on  ./caplock_led_on.cpp
g++ -O2 -Wall -std=c++17 -o ./bin/off ./caplock_led_off.cpp

XDEV="AT Translated Set 2 keyboard"

# locate the device in `xinput list` and parse its id (empty = not present);
# "|| true" keeps a grep/SIGPIPE miss from tripping set -e / pipefail
xdev_id() {
    xinput list 2>/dev/null | grep -F "$XDEV" | head -n1 |
        sed -n 's/.*id=\([0-9]\+\).*/\1/p' || true
}

if [ "$DKB" = "on" ]; then
    # keyd must not grab the device, otherwise X has nothing to disable:
    # uncomment the exclusion, but only in the deployed config -- ./keyd.conf
    # itself keeps "# -0001:0001".
    sed 's/^[[:space:]]*#[[:space:]]*-0001:0001/-0001:0001/' ./keyd.conf \
        | sudo tee /etc/keyd/default.conf > /dev/null
else
    # coming from a previous --DKB=on: re-enable at X while the device is
    # still visible, before keyd re-grabs it on restart
    xinput enable "$(xdev_id)" 2>/dev/null || true
    sudo cp ./keyd.conf /etc/keyd/default.conf
fi

sudo systemctl status keyd --no-pager
sudo systemctl restart keyd

if [ "$DKB" = "on" ]; then
    sleep 1 # Extra time delay just to make sure

    # keyd releases the device with a short hotplug lag; one retry covers it
    id=$(xdev_id)
    [ -n "$id" ] || { sleep 1; id=$(xdev_id); }
    if [ -n "$id" ]; then
        xinput disable "$id" && echo "built-in keyboard disabled via xinput (id=$id)" ||
            echo "warning: could not disable '$XDEV' via xinput" >&2
    else
        echo "warning: '$XDEV' not found in xinput list (X session? device still grabbed?)" >&2
    fi
fi

# Touchpad tap-to-click helpers: the monitor runs toggle_touchpad_off.sh when
# the listener starts and toggle_touchpad_on.sh on reset (see keyd_monitor.py:
# set_tapping / reset_keyd_config). Mark them executable now and stage them
# next to the deployed monitor below.
chmod +x ./toggle_touchpad_on.sh ./toggle_touchpad_off.sh

sudo chmod +x ./keyd_monitor.py
sudo cp ./keyd_monitor.py /usr/local/bin/keyd_monitor.py
# The monitor resolves bin/{on,off} next to its own file.
sudo mkdir -p /usr/local/bin/bin
sudo cp ./bin/on ./bin/off /usr/local/bin/bin/
sudo /usr/local/bin/keyd_monitor.py

sleep 1
./toggle_touchpad_on.sh

popd > /dev/null
