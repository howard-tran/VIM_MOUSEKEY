#!/usr/bin/env bash
#
# toggle_touchpad_on.sh -- re-enable libinput tap-to-click on the touchpad.
#
# The mirror image of toggle_touchpad_off.sh. keyd_monitor.py calls this
# inside reset_keyd_config() (the once-per-process cleanup on exit, Ctrl-C,
# SIGTERM, or an imminent sleep/power-off) to hand tapping back to the user
# when the mouse-key listener stops.
#
# Best-effort: a missing touchpad or an unreachable X session prints a note
# to stderr and exits 0 so the caller never aborts.

set -uo pipefail

STATE=1                                  # 1 = tapping on
PROP="libinput Tapping Enabled"

# Locate the touchpad in `xinput list` and parse its id (empty = absent).
# Case-insensitive so "Touchpad" / "TouchPad" both match; greedy .*id=
# keeps the real device id, not any earlier field. "|| true" keeps a grep/
# SIGPIPE miss from tripping pipefail.
touchpad_id() {
    xinput list 2>/dev/null | grep -iF "touchpad" | head -n1 |
        sed -n 's/.*id=\([0-9]\+\).*/\1/p' || true
}

id="$(touchpad_id)"
if [ -z "$id" ]; then
    echo "touchpad: no 'Touchpad' device in xinput list; leaving tapping as-is" >&2
    exit 0
fi

# Only act if the device actually exposes the libinput property (VM /
# passthrough pointers can report as touchpads without libinput props).
if ! xinput list-props "$id" 2>/dev/null | grep -qF "$PROP"; then
    echo "touchpad id=$id has no '$PROP' property; nothing to change" >&2
    exit 0
fi

if xinput set-prop "$id" "$PROP" "$STATE" 2>/dev/null; then
    echo "touchpad id=$id: '$PROP' -> $STATE (tapping on)"
else
    echo "touchpad id=$id: failed to set '$PROP' -> $STATE" >&2
fi
exit 0
