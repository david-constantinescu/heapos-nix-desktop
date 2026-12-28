"""Settings pages and system actions the panel can run."""
import shutil
from dataclasses import dataclass, field

from .settings_index import ENTRIES

LOCK_CONFIG = "/etc/xdg/hypr/hyprlock.conf"
SETTINGS_APP = "org.heapos.Settings.desktop"


@dataclass
class Action:
    key: str
    title: str
    subtitle: str
    icon: str
    argv: list
    kind: str = "action"            # "setting" or "action"
    keywords: list = field(default_factory=list)
    confirm: str = ""               # asks for a second Enter
    delay_ms: int = 0               # time for the panel to disappear first
    app_id: str = ""                # hidden when this app is listed itself
    direct: bool = False            # quick system command: wait for it and report failure


def _page(key, title, subtitle, icon, page, keywords):
    """One page of the Settings app."""
    return Action(key, title, subtitle, icon, ["heap-settings", "--page", page], "setting", keywords)


ACTIONS = [
    _page("wifi", "Wi-Fi", "Choose a network to join", "network-wireless-symbolic", "network",
          ["wifi", "wireless", "internet", "network"]),
    Action("vpn", "Network connections", "Wired, VPN and saved networks",
           "network-wired-symbolic", ["nm-connection-editor"], "setting",
           ["ethernet", "vpn", "ip address"]),
    _page("bluetooth", "Bluetooth", "Pair and connect devices", "bluetooth-symbolic", "bluetooth",
          ["headphones", "mouse", "speaker", "pair"]),
    _page("sound", "Sound", "Volume, speakers and microphone", "audio-volume-high-symbolic", "sound",
          ["audio", "volume", "speakers", "microphone", "output"]),
    _page("displays", "Displays", "Screens, resolution and scaling", "video-display-symbolic",
          "displays", ["screen", "monitor", "resolution", "scale", "rotate"]),
    _page("keyboard", "Keyboard", "Layout", "input-keyboard-symbolic", "keyboard",
          ["keyboard layout", "language", "typing"]),
    _page("timezone", "Time zone", "Clock and region", "preferences-system-time-symbolic",
          "timezone", ["clock", "time", "date"]),
    _page("theme", "Theme and colours", "Accent colour, wallpaper, dark or light",
          "preferences-desktop-appearance-symbolic", "appearance",
          ["theme", "appearance", "accent color", "colour", "wallpaper", "background"]),
    _page("updates", "Updates", "Check for and install system updates",
          "software-update-available-symbolic", "updates",
          ["updates", "upgrade", "check for updates", "software update", "automatic updates"]),
    _page("about", "About this computer", "Versions and hardware", "help-about-symbolic", "about",
          ["about", "system information", "version"]),
    Action("settings", "Settings", "Change how HeapOS works", "preferences-system-symbolic",
           ["heap-settings"], "setting", ["preferences", "options", "control panel"],
           app_id=SETTINGS_APP),
    Action("dark", "Switch to dark mode", "Appearance", "weather-clear-night-symbolic",
           ["heap-theme", "set", "mode", "dark"], keywords=["dark mode", "theme", "night"]),
    Action("light", "Switch to light mode", "Appearance", "weather-clear-symbolic",
           ["heap-theme", "set", "mode", "light"], keywords=["light mode", "theme", "day"]),
    Action("store", "Software store", "Install and remove apps", "system-software-install-symbolic",
           ["heap-store"], keywords=["store", "install apps", "software", "packages"],
           app_id="org.heapos.Store.desktop"),
    Action("screenshot", "Screenshot", "Capture the whole screen", "camera-photo-symbolic",
           ["heap-screenshot"], keywords=["screenshot", "capture screen", "print screen"],
           delay_ms=350),
    Action("screenshot-area", "Screenshot of an area", "Drag to choose what to capture",
           "camera-photo-symbolic", ["heap-screenshot", "area"],
           keywords=["screenshot", "capture area", "snip"], delay_ms=350),
    Action("clipboard", "Clipboard history", "Copy something you copied earlier",
           "edit-paste-symbolic", ["heap-clipboard"], keywords=["clipboard", "paste", "copied"],
           delay_ms=150),
    Action("lock", "Lock screen", "Keeps everything running", "system-lock-screen-symbolic",
           ["hyprlock", "-c", LOCK_CONFIG], keywords=["lock"]),
    Action("sleep", "Sleep", "Suspend the computer", "media-playback-pause-symbolic",
           ["systemctl", "suspend"], keywords=["sleep", "suspend"], direct=True),
    Action("logout", "Log out", "Your apps reopen next time", "system-log-out-symbolic",
           ["uwsm", "stop"], keywords=["logout", "sign out"],
           confirm="Press Enter again to log out", direct=True),
    Action("restart", "Restart", "Your apps reopen next time", "system-reboot-symbolic",
           ["systemctl", "reboot"], keywords=["reboot", "restart computer"],
           confirm="Press Enter again to restart", direct=True),
    Action("shutdown", "Shut down", "Your apps reopen next time", "system-shutdown-symbolic",
           ["systemctl", "poweroff"], keywords=["shutdown", "power off", "turn off"],
           confirm="Press Enter again to shut down", direct=True),
]


def setting_actions():
    """One entry for every single setting, each opening the page it is on."""
    return [Action("setting:" + key, title, page_title, "preferences-system-symbolic",
                   ["heap-settings", "--page", page], "setting", list(keywords))
            for key, title, page_title, page, keywords in ENTRIES]


def available(which=shutil.which):
    """Only actions whose programs exist, so nothing in the list is dead."""
    return [action for action in ACTIONS + setting_actions() if which(action.argv[0])]
