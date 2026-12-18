"""heap-dock: the bar at the top ("the dock"), its menu, control center and the app switcher."""
import os
import sys
from ctypes import CDLL


def main(argv, env=os.environ):
    if argv:
        print(__doc__, file=sys.stderr)
        return 2
    # the layer shell has to be loaded before GTK brings in the Wayland library
    CDLL(env.get("HEAP_LAYER_SHELL") or "libgtk4-layer-shell.so.0")
    import gi
    for name, version in (("Gtk", "4.0"), ("Adw", "1"), ("Gtk4LayerShell", "1.0"), ("PangoCairo", "1.0")):
        gi.require_version(name, version)
    import ui
    return ui.Dock().run([])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
