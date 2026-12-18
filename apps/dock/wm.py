"""Which window manager is under the dock: Hyprland (the full editions) or labwc (HeapOS Lite).

The dock imports this as its backend; both modules have the same functions
(clients, focus, close, launch, run, Events).
"""
import os


def pick(env=os.environ):
    if env.get("HEAP_WM") in ("hypr", "labwc"):
        return env["HEAP_WM"]
    if env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hypr"
    desktop = (env.get("XDG_CURRENT_DESKTOP") or "").lower()
    if "labwc" in desktop or os.path.exists("/etc/heap-lite"):
        return "labwc"
    return "hypr"


if pick() == "labwc":
    from labwc import *  # noqa: F401,F403
else:
    from hypr import *  # noqa: F401,F403
