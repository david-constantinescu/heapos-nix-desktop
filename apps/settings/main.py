"""heap-settings [--page NAME]

Pages: appearance, displays, network, bluetooth, sound, keyboard, timezone, updates, about.
"""
import sys

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, GLib  # noqa: E402

from window import SettingsWindow  # noqa: E402

APP_ID = "org.heapos.Settings"


class SettingsApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None
        self.add_main_option("page", 0, GLib.OptionFlags.NONE, GLib.OptionArg.STRING,
                             "Open one page", "NAME")

    def do_command_line(self, command_line):
        # runs in the first instance, also for later "heap-settings --page x" calls
        options = command_line.get_options_dict().end().unpack()
        if self.window is None:
            self.window = SettingsWindow(self)
        self.window.present()
        self.window.open_page(options.get("page"))
        return 0


if __name__ == "__main__":
    sys.exit(SettingsApp().run(sys.argv))
