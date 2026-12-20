
"""

"""

"""
I want to disable touchpad tapping when mouse_full/keyd_monitor.py is run
Then revert it back in reset_keyd_config()

I want you to build 2 scripts
+ toggle_touchpad_on.sh
+ toggle_touchpad_off.sh

The mouse_full/keyd_monitor.sh will chmod +x these 2 file before stepping into the python listener
Python listener only call these 2 sh script
"""

import threading

def find_touchpad_id():
    """
    xinput list | grep -F "Touchpad" | head -n1 |
        sed -n 's/.*id=\([0-9]\+\).*/\1/p' || true
    """
    return 1

# state = 0 | 1
def set_tapping(state):
    touchpad_id = find_touchpad_id()
    f"""
    xinput set-prop {touchpad_id} "libinput Tapping Enabled" {state}
    """

class VirtualMouse: pass
def run(source, mouse: VirtualMouse):

    set_tapping(0)
    
    try:
        for line in source: pass
    finally: pass

_reset_lock = threading.Lock()
def reset_keyd_config():
    global _reset_done
    with _reset_lock:
        if _reset_done: return
        _reset_done = True

        # >>> Reset keyd config >>>

        # <<<<<<

        set_tapping(1)
