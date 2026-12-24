#!/bin/bash

# setup_keyd_hook.sh -- install the system hooks that manage keyd around
# power transitions:
#
#   1. /usr/lib/systemd/system-sleep/reset-keyd  (suspend/hibernate)
#        pre  -> /usr/local/sbin/disable-keyd-config
#                (DISABLE the built-in keyboard before the machine sleeps)
#        post -> /usr/local/sbin/reset-keyd-config
#                (ENABLE the keyboard again after it wakes)
#   2. /etc/systemd/system/reset-keyd.service    (shutdown.target: power-off + reboot)
#        -> /usr/local/sbin/reset-keyd-config
#
# disable-keyd-config (pre) simply STOPS keyd -- which releases its
# EVIOCGRAB of every device so the raw built-in keyboard reappears in X --
# then xinput-disables that device (retrying briefly for libinput's
# hotplug lag). The post hook starts keyd again with the blank config.
#
# reset-keyd-config (post/shutdown) is the inverse:
#   - copies the staged /usr/local/keyd_conf/reset.conf over
#     /etc/keyd/default.conf and reloads keyd (reload clears every layer --
#     keyd has no IPC to release a held key),
#   - turns the capslock LED off (the mouse-mode indicator; mirrors
#     bin/off: write 0 to every /sys/class/leds/*::capslock brightness),
#   - re-enables the built-in keyboard via xinput (the pre hook -- or
#     keyd_monitor.sh --DKB=on -- may have disabled it at the X level; a
#     resume KEEPS the X session, so without this the keyboard would be
#     untypeable after wake).
# Without the hooks, a machine that slept or rebooted while the monitor was
# still configured would come back / boot into the mouse bindings with no
# monitor listening: vim keys swallowed, nothing driving them. Re-run
# keyd_monitor.sh after a reset to use the mode again.
#
# Usage:  sudo ./setup_keyd_hook.sh          (idempotent, safe to re-run)
# Remove: sudo rm /usr/lib/systemd/system-sleep/reset-keyd \
#               /usr/local/sbin/reset-keyd-config \
#               /usr/local/sbin/disable-keyd-config
#         sudo systemctl disable --now reset-keyd.service
#         sudo rm /etc/systemd/system/reset-keyd.service
#         sudo systemctl daemon-reload

set -e

if [[ $EUID -ne 0 ]]; then
    echo "Please run as root: sudo $0"
    exit 1
fi

# Resolve the staged config next to THIS script, not the caller's CWD
# (typical invocation: sudo ./mouse_full/setup_keyd_hook.sh from the repo root).
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RESET_SRC="$SRC_DIR/reset.conf"

if [[ ! -f "$RESET_SRC" ]]; then
    echo "cannot find $RESET_SRC" >&2
    exit 1
fi

CONF_DIR="/usr/local/keyd_conf"
COMMAND="/usr/local/sbin/reset-keyd-config"
COMMAND_DISABLE="/usr/local/sbin/disable-keyd-config"

# Stage the pristine config the hooks copy back into place.
echo "Staging $RESET_SRC -> $CONF_DIR/reset.conf"
mkdir -p "$CONF_DIR"
cp "$RESET_SRC" "$CONF_DIR/reset.conf"
chmod 644 "$CONF_DIR/reset.conf"

echo "Installing keyd reset command..."

cat > "$COMMAND" <<'EOF'
#!/bin/bash
# Blanked keyd config + capslock LED off + xinput keyboard back on.
# Runs from the system-sleep (pre) and shutdown hooks: every step is
# guarded and time-bounded so nothing here can ever abort a transition.

[[ -f /usr/local/keyd_conf/reset.conf && -d /etc/keyd ]] || exit 0
cp /usr/local/keyd_conf/reset.conf /etc/keyd/default.conf
sync   # make sure the blank config survives the imminent power loss

# --- capslock LED off -------------------------------------------------------
# Same mechanism as bin/off (caplock_led_off.cpp): write 0 to the
# brightness of every /sys/class/leds/*::capslock device; the kernel
# (input-leds) mirrors the state across keyboards. A monitor killed -9
# before its exit path would otherwise leave the light on across a resume.
for f in /sys/class/leds/*::capslock/brightness; do
    [[ -w "$f" ]] && printf '0' > "$f" 2>/dev/null || true
done

# --- re-enable the built-in keyboard via xinput -----------------------------
# The hook runs as root with no session env: find the ACTIVE seat0 user
# (skip the greeter), then probe each X display socket with that user's
# auth cookie until xinput answers and the device is there. Best-effort:
# a Wayland-only box, or a session already torn down at shutdown, just
# skips (xinput state is session-scoped -- a reboot resets it anyway).
XDEV="AT Translated Set 2 keyboard"
if command -v xinput >/dev/null 2>&1; then
    uid="$(loginctl list-sessions --no-legend 2>/dev/null |
           awk '$4 == "seat0" && $6 == "active" &&
                $3 != "gdm" && $3 != "lightdm" && $3 != "sddm" {print $2; exit}')"
    user="$(id -nu "$uid" 2>/dev/null || true)"
    home="$(getent passwd "$uid" 2>/dev/null | cut -d: -f6)"
    if [[ -n "$user" && -n "$home" ]]; then
        for sock in /tmp/.X11-unix/X*; do
            [[ -S "$sock" ]] || continue
            disp=":${sock##*/X}"
            for xa in "$home/.Xauthority" \
                      "/run/user/$uid/gdm/Xauthority" \
                      "/run/user/$uid/.mutter-Xwaylandauth."*; do
                [[ -f "$xa" ]] || continue
                out="$(timeout 5 env DISPLAY="$disp" XAUTHORITY="$xa" \
                       xinput list 2>/dev/null || true)"
                [[ -n "$out" ]] || continue
                id="$(printf '%s\n' "$out" | grep -F "$XDEV" | head -n1 |
                      sed -n 's/.*id=\([0-9]\+\).*/\1/p')"
                [[ -n "$id" ]] || continue   # this X lacks the device: next one
                timeout 5 env DISPLAY="$disp" XAUTHORITY="$xa" \
                    xinput enable "$id" 2>/dev/null || true
                break 2
            done
        done
    fi
fi

# --- apply the blank config (clears every keyd layer) ------------------------
# Only meaningful while keyd is alive; a timeout keeps keyd from ever
# blocking the transition (it may already be going down at shutdown).
# This will reset the touchpad setting in case you disable it before.
timeout 5 systemctl restart keyd 2>/dev/null || true
EOF

chmod 755 "$COMMAND"

echo "Installing keyd disable command..."

cat > "$COMMAND_DISABLE" <<'EOF'
#!/bin/bash
# Stop keyd and xinput-DISABLE the built-in keyboard at the X level.
# Runs from the system-sleep (pre) hook, right before the machine
# suspends: every step is guarded and time-bounded so nothing here can
# ever abort the transition.

# --- stop keyd ---------------------------------------------------------------
# Stopping the daemon releases its EVIOCGRAB of every keyboard, so the raw
# built-in device reappears in X where xinput can reach it (a keyd-held
# device is invisible to xinput). The post hook (reset-keyd-config) starts
# keyd again with the blank config after resume.
timeout 5 systemctl stop keyd 2>/dev/null || true

# --- xinput disable ----------------------------------------------------------
# Same session discovery as reset-keyd-config (root, no session env), but
# the device only appears AFTER keyd stopped: retry briefly to cover
# libinput's hotplug lag. Hard-bounded: a few 2s probes and ~2s of sleeps
# at most, since suspend starts when this script returns.
XDEV="AT Translated Set 2 keyboard"
if command -v xinput >/dev/null 2>&1; then
    uid="$(loginctl list-sessions --no-legend 2>/dev/null |
           awk '$4 == "seat0" && $6 == "active" &&
                $3 != "gdm" && $3 != "lightdm" && $3 != "sddm" {print $2; exit}')"
    user="$(id -nu "$uid" 2>/dev/null || true)"
    home="$(getent passwd "$uid" 2>/dev/null | cut -d: -f6)"
    if [[ -n "$user" && -n "$home" ]]; then
        for attempt in 1 2 3 4 5; do
            for sock in /tmp/.X11-unix/X*; do
                [[ -S "$sock" ]] || continue
                disp=":${sock##*/X}"
                for xa in "$home/.Xauthority" \
                          "/run/user/$uid/gdm/Xauthority" \
                          "/run/user/$uid/.mutter-Xwaylandauth."*; do
                    [[ -f "$xa" ]] || continue
                    out="$(timeout 2 env DISPLAY="$disp" XAUTHORITY="$xa" \
                           xinput list 2>/dev/null || true)"
                    [[ -n "$out" ]] || continue
                    id="$(printf '%s\n' "$out" | grep -F "$XDEV" | head -n1 |
                          sed -n 's/.*id=\([0-9]\+\).*/\1/p')"
                    [[ -n "$id" ]] || continue   # not in this X yet: retry
                    timeout 2 env DISPLAY="$disp" XAUTHORITY="$xa" \
                        xinput disable "$id" 2>/dev/null || true
                    exit 0
                done
            done
            sleep 0.4
        done
    fi
fi
EOF

chmod 755 "$COMMAND_DISABLE"

# 1. Sleep hook (systemd system-sleep: $1 = pre|post, $2 = suspend|hibernate|...)
echo "Installing sleep hook..."

mkdir -p /usr/lib/systemd/system-sleep

cat > /usr/lib/systemd/system-sleep/reset-keyd <<'EOF'
#!/bin/bash
# pre : disable the built-in keyboard before the machine sleeps
# post: enable it again (blank keyd config) after it wakes

case "$1" in
    pre)
        /usr/local/sbin/disable-keyd-config
        ;;
    post)
        /usr/local/sbin/reset-keyd-config
        ;;
esac
EOF

chmod 755 /usr/lib/systemd/system-sleep/reset-keyd

# 2. Shutdown / reboot hook
echo "Installing shutdown hook..."

cat > /etc/systemd/system/reset-keyd.service <<'EOF'
[Unit]
Description=Reset keyd configuration before shutdown
DefaultDependencies=no
Before=shutdown.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/reset-keyd-config
# Every step is internally bounded (timeout 5 per xinput/keyd call); this
# caps the whole unit so a hung cp/sync can never stall shutdown. The
# critical file reset happens FIRST, so even a mid-probe kill leaves the
# next boot clean.
TimeoutStartSec=30

[Install]
WantedBy=shutdown.target
EOF

systemctl daemon-reload
systemctl enable reset-keyd.service

echo "Both hooks installed successfully."
echo "  test manually:  $COMMAND_DISABLE   (disables the keyboard)"
echo "                  $COMMAND           (re-enables it)"
echo "  journal at next boot: sudo journalctl -b -1 -u reset-keyd.service"
