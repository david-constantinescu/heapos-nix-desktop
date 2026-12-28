"""The dock window."""
import os
import signal
import time

from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gtk, Gtk4LayerShell as Layer, Pango

import docklib
import wm as hypr
import media
import notes
import session
from menu import SystemMenu
from usagebar import UsageButton
from panel import Panel
from run import Follow, command
import system
from switcher import Switcher
from widgets import Battery, Dots, Hardware, Marquee, Progress, icon_button

HERE = os.path.dirname(os.path.abspath(__file__))
NAME_LENGTH = 14


def force_quit(windows):
    """Kill the processes that own these windows. A window with no process number is only asked to close."""
    for window in windows:
        pid = window.get("pid") or 0
        if pid > 1 and pid != os.getpid():
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                hypr.close(window["address"])
        else:
            hypr.close(window["address"])


class AppButton(Gtk.Button):
    """An open app in the bar: its name, bold while in use, with a dot for every window."""

    def __init__(self, dock, app_id):
        super().__init__(valign=Gtk.Align.CENTER)
        self.dock, self.app_id = dock, app_id
        self.shift, self.sliding = 0.0, None  # drawn this far from its place (dragging); the animation back
        self.add_css_class("app")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.dots = Dots()
        box.append(self.dots)
        # both weights sit in one place, so the neighbours do not move when the app comes forward
        self.names = Gtk.Stack()
        name = dock.apps.name(app_id)
        for weight in ("plain", "bold"):
            text = Gtk.Label(label=name, ellipsize=Pango.EllipsizeMode.END,
                             width_chars=min(len(name), 6), max_width_chars=NAME_LENGTH)
            text.add_css_class(weight)
            self.names.add_named(text, weight)
        box.append(self.names)
        self.set_child(box)
        self.connect("clicked", lambda _b: dock.open_app(app_id))
        for button, action in ((2, lambda: hypr.launch(app_id)), (3, self.menu)):
            click = Gtk.GestureClick(button=button)
            click.connect("pressed", lambda _g, _n, _x, _y, act=action: act())
            self.add_controller(click)

    def do_snapshot(self, snapshot):
        snapshot.save()
        snapshot.translate(Graphene.Point().init(self.shift, 0))
        Gtk.Button.do_snapshot(self, snapshot)
        snapshot.restore()

    def set_shift(self, x):
        self.shift = x
        self.queue_draw()

    def hold_at(self, x):
        """Under the pointer while dragged: no animation."""
        if self.sliding:
            self.sliding.pause()
            self.sliding = None
        self.set_shift(x)

    def slide_from(self, x):
        """Drawn x away from its place, then eased into it (not at all if animations are turned off)."""
        self.hold_at(x)
        self.sliding = Adw.TimedAnimation.new(self, x, 0, 180, Adw.CallbackAnimationTarget.new(self.set_shift))
        self.sliding.set_easing(Adw.Easing.EASE_OUT_CUBIC)
        self.sliding.play()

    def show_state(self, windows, focused):
        self.dots.set_count(docklib.dots(windows))
        self.names.set_visible_child_name("bold" if focused else "plain")
        name = self.dock.apps.name(self.app_id)
        count = len(windows)
        self.set_tooltip_text(name if count < 2 else "%s, %d windows" % (name, count))
        self.update_property([Gtk.AccessibleProperty.LABEL],
                             ["%s, %d open windows" % (name, count) if count else name])

    def menu(self):
        popover = Gtk.Popover(has_arrow=False)
        popover.add_css_class("panel")
        popover.add_css_class("app-menu")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        popover.set_child(box)

        def item(text, action):
            button = Gtk.Button(label=text)
            button.add_css_class("flat")
            button.get_child().set_xalign(0)
            button.get_child().set_max_width_chars(36)
            button.get_child().set_ellipsize(3)  # at the end
            button.connect("clicked", lambda _b: (popover.popdown(), action()))
            box.append(button)

        self.dock.refresh()  # window titles may have changed since
        windows = self.dock.groups.get(self.app_id, [])
        for window in windows:
            item(window.get("title") or self.dock.apps.name(self.app_id),
                 lambda address=window["address"]: hypr.focus(address))
        if windows:
            box.append(Gtk.Separator())
        if self.dock.apps.installed(self.app_id):
            item("New Window", lambda: hypr.launch(self.app_id))
        if windows:
            # ends the app at once, hung or not (unsaved work is lost); Super+Q is still the polite quit
            item("Force Quit", lambda: force_quit(windows))
        popover.set_parent(self)
        popover.connect("closed", lambda p: GLib.idle_add(p.unparent))
        popover.popup()


class NowPlaying(Gtk.Box):
    """Album picture, scrolling title, previous / play / next, and where the track is."""

    def __init__(self):
        super().__init__(spacing=8, valign=Gtk.Align.CENTER, visible=False)
        self.add_css_class("media")
        self.state, self.art_url, self.player = None, None, None
        self.wanted = True  # Settings can keep the player out of the bar
        self.art = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        self.art.set_pixel_size(28)
        self.art.set_overflow(Gtk.Overflow.HIDDEN)
        self.art.add_css_class("art")
        self.append(self.art)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=240, valign=Gtk.Align.CENTER)
        self.title = Marquee(240)
        bottom = Gtk.Box(spacing=6)
        self.elapsed = Gtk.Label()
        self.length = Gtk.Label()
        self.progress = Progress(lambda share: self.state and self.player.seek(self.state, share))
        for widget in (self.elapsed, self.progress, self.length):
            bottom.append(widget)
        self.elapsed.add_css_class("time")
        self.length.add_css_class("time")
        column.append(self.title)
        column.append(bottom)
        self.timeline = bottom
        self.append(column)

    def show_state(self, state):
        self.state = state
        self.set_visible(state is not None and self.wanted)
        if state is None:
            return
        self.title.set_text(state["title"])
        self.title.set_moving(state["playing"])
        length = state["length"]
        self.timeline.set_visible(length > 0)  # no length, no bar: a stuck 0:00 would be made up
        self.elapsed.set_label(docklib.clock_time(state["position"]))
        self.length.set_label(docklib.clock_time(length))
        self.progress.set_share(state["position"] / length if length else 0)
        if state["art"] != self.art_url:
            self.art_url = url = state["art"]
            cache = os.path.join(GLib.get_user_cache_dir(), "heap", "art")

            def show(path):
                if url != self.art_url:
                    return
                if path:
                    self.art.set_from_file(path)
                else:
                    self.art.set_from_icon_name("audio-x-generic-symbolic")

            media.art_file(url, cache, show)


class Status(Gtk.Button):
    """Network, Bluetooth, sound and battery in one; opens the control center."""

    def __init__(self, recording):
        super().__init__(valign=Gtk.Align.CENTER)
        self.add_css_class("status")
        self.recording = recording  # the bar's own stop button, seen only while recording
        box = Gtk.Box(spacing=10)
        self.network = Gtk.Image.new_from_icon_name("network-offline-symbolic")
        self.bluetooth = Gtk.Image.new_from_icon_name("bluetooth-active-symbolic")
        self.bluetooth.set_visible(False)
        self.sound = Gtk.Image.new_from_icon_name("audio-volume-high-symbolic")
        self.battery = Battery()
        self.power, self.power_shown = docklib.Steady(), None
        for widget in (self.network, self.bluetooth, self.sound, self.battery):
            box.append(widget)
        self.set_child(box)
        self.set_tooltip_text("Control Center")
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Control Center"])
        self.panel = Panel(self.refresh, docklib.prefs_path(os.environ))
        self.connect("clicked", lambda _b: self.panel.toggle())
        self.refresh()
        # told about changes as they happen; the slow round is for signal strength and the battery
        self.watches = [Follow(["nmcli", "monitor"], lambda _line: True, self.show_network),
                        Follow(["pactl", "subscribe"], docklib.sound_event, self.show_sound)]
        GLib.timeout_add_seconds(30, self._tick)
        GLib.timeout_add(500, self._power)  # the cable: looked at often, believed after it holds (docklib.Steady)

    def _tick(self):
        self.refresh()
        return True

    def _power(self):
        state = self.power.read(docklib.battery(), time.monotonic())
        if state != self.power_shown:
            self.power_shown = state
            self.battery.set_state(state)
        return True

    def refresh(self):
        self.show_network()
        self.show_sound()
        command(["bluetoothctl", "devices", "Connected"],
                lambda ok, out, _e: self.bluetooth.set_visible(ok and out.startswith("Device ")))
        self._power()
        system.SWITCHES["record"].read(lambda on, _words, _there: self.recording.set_visible(on))

    def show_network(self):
        command(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "device"], self._show_network)

    def show_sound(self):
        command(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], self._show_sound)

    def _show_network(self, _ok, out, _err):
        kind, _name = docklib.parse_devices(out)
        if kind == "ethernet":
            self.network.set_from_icon_name("network-wired-symbolic")
        elif kind == "wifi":
            command(["nmcli", "-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list", "--rescan", "no"],
                    self._show_signal)
        elif kind:
            self.network.set_from_icon_name("network-cellular-signal-good-symbolic")
        else:
            self.network.set_from_icon_name("network-offline-symbolic")

    def _show_signal(self, _ok, out, _err):
        used = next((n for n in docklib.parse_wifi(out) if n["active"]), None)
        level = docklib.signal_level(used["signal"]) if used else "good"
        self.network.set_from_icon_name("network-wireless-signal-%s-symbolic" % level)

    def _show_sound(self, _ok, out, _err):
        state = docklib.parse_volume(out)
        if state:
            self.sound.set_from_icon_name(docklib.volume_icon(*state))


class Dock(Adw.Application):
    def __init__(self):
        super().__init__(application_id="org.heapos.Dock")
        self.apps = docklib.Apps(os.environ)
        self.groups, self.seen, self.shown, self.buttons = {}, [], None, {}
        self.order = docklib.load_order(docklib.order_path(os.environ))
        self.dragged, self.pointer = None, None  # the app being moved by hand; the pointer over the names
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)  # as its own css is
        for name, run in (("close-panel", self.close_panels), ("edit-controls", lambda: self.status.panel.edit_controls()),
                          ("switch-next", lambda: self.switcher.move(1)),
                          ("switch-prev", lambda: self.switcher.move(-1)),
                          ("switch-commit", lambda: self.switcher.commit()),
                          ("switch-windows", self.cycle_windows),
                          ("quit-app", self.quit_app),
                          ("grab-app", self.grab_app), ("drop-app", self.drop_app)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, act=run: self.window and act())
            self.add_action(action)
        action = Gio.SimpleAction.new("open-number", GLib.VariantType.new("i"))
        action.connect("activate", lambda _a, number: self.open_number(number.get_int32()))
        self.add_action(action)

    # ---- moving an app along the bar: Super and drag. Hyprland keeps the click for itself (Super moves
    # windows), so it says when the drag starts and ends; the pointer is followed here.

    def _widths(self):
        widths = {}
        for app_id, button in self.buttons.items():
            ok, bounds = button.compute_bounds(self.names)  # where it belongs, whatever it is drawn at
            widths[app_id] = bounds.get_width() if ok else 0
        return widths

    def grab_app(self):
        self.drop_app()
        if self.pointer is None:
            return
        start, widths = 0, self._widths()
        for app_id in self.shown or []:
            if start <= self.pointer < start + widths[app_id]:
                self.dragged, self.hold = app_id, self.pointer - start
                self.buttons[app_id].add_css_class("dragged")
                return
            start += widths[app_id]

    def drop_app(self):
        if self.dragged is None:
            return
        button = self.buttons.get(self.dragged)
        if button:
            button.remove_css_class("dragged")
            button.slide_from(button.shift)
        self.dragged = None
        self.order = docklib.save_order(docklib.order_path(os.environ), self.order, self.shown or [])

    def _pointed(self, x):
        self.pointer = x
        if self.dragged not in self.buttons:
            return
        widths = self._widths()
        others = [a for a in self.shown if a != self.dragged]
        left = max(0, min(x - self.hold, sum(widths[a] for a in others)))  # it stays within the row
        items = docklib.move(self.shown, self.dragged, docklib.nearest_place([widths[a] for a in others], left))
        starts = lambda order: {a: sum(widths[b] for b in order[:n]) for n, a in enumerate(order)}
        now = starts(items)
        if items != self.shown:
            before = starts(self.shown)
            self.seen[:], self.shown = items, list(items)
            place = items.index(self.dragged)
            self.names.reorder_child_after(self.buttons[self.dragged],
                                           self.buttons[items[place - 1]] if place else None)
            for app_id in others:  # the ones that made room glide to their new places
                button = self.buttons[app_id]
                if before[app_id] != now[app_id]:
                    button.slide_from(before[app_id] + button.shift - now[app_id])
        self.buttons[self.dragged].hold_at(left - now[self.dragged])

    def _left(self, *_):
        self.pointer = None
        self.drop_app()

    def open_number(self, number):
        """Super+1, 2, 3...: that name on the bar. Again goes through the app's windows."""
        self.refresh()
        app_id = docklib.numbered(self.shown or [], number)
        if app_id:
            self.open_app(app_id)

    def quit_app(self):
        """Super+Q, as Cmd+Q: every window of the app in use closes, not just the one."""
        windows = [w for w in hypr.clients() if w.get("mapped", True)]
        front = min(windows, key=lambda w: w.get("focusHistoryID", 99), default=None)
        if not front or not front.get("class"):
            return
        for w in windows:
            if w.get("class") == front["class"]:
                hypr.close(w["address"])

    def close_panels(self):
        """Super pressed again, or the like: whatever the bar has open goes away."""
        self.status.panel.popdown()
        self.hardware.popover.popdown()
        self.system_menu.popover.popdown()
        self.clock_popover.popdown()

    def do_activate(self):
        if self.window:
            return
        self._load_style()
        self.window = Gtk.ApplicationWindow(application=self, title="Dock")
        self.window.add_css_class("dock")
        Layer.init_for_window(self.window)
        Layer.set_namespace(self.window, "heap-dock")
        Layer.set_layer(self.window, Layer.Layer.TOP)  # hidden behind fullscreen windows
        for edge in (Layer.Edge.TOP, Layer.Edge.LEFT, Layer.Edge.RIGHT):
            Layer.set_anchor(self.window, edge, True)
        Layer.auto_exclusive_zone_enable(self.window)
        Layer.set_keyboard_mode(self.window, Layer.KeyboardMode.NONE)

        # three parts, as on a Mac: menu and apps, what is playing in the very middle, then the rest
        left = Gtk.Box(hexpand=True)
        # the very top left of the screen, left of the logo: show the desktop, and click again to get the apps back
        corner = Gtk.Button(tooltip_text="Show desktop")
        corner.add_css_class("corner")
        corner.update_property([Gtk.AccessibleProperty.LABEL], ["Show desktop"])
        corner.connect("clicked", lambda _b: hypr.show_desktop())
        left.append(corner)
        self.system_menu = SystemMenu()
        left.append(self.system_menu)
        self.names = Gtk.Box()
        follow = Gtk.EventControllerMotion()
        follow.connect("enter", lambda _c, x, _y: self._pointed(x))
        follow.connect("motion", lambda _c, x, _y: self._pointed(x))
        follow.connect("leave", self._left)
        self.names.add_controller(follow)
        # asks for no width of its own, so each side gets exactly half of what the player leaves, and with
        # very many apps open the names scroll instead of pushing the player off centre
        self.scroller = Gtk.ScrolledWindow(child=self.names, hexpand=True, vscrollbar_policy=Gtk.PolicyType.NEVER,
                                           hscrollbar_policy=Gtk.PolicyType.EXTERNAL)
        left.append(self.scroller)
        self.playing = NowPlaying()
        self.playing.set_hexpand(False)  # its own size: the sides share the rest equally
        right = Gtk.Box(hexpand=True, halign=Gtk.Align.END)
        stop = icon_button("media-record-symbolic", "Stop recording", self._stop_recording, "recording")
        stop.set_visible(False)
        right.append(stop)
        self.hardware = Hardware()
        right.append(self.hardware)
        right.append(UsageButton())  # Claude and OpenCode plan use, between the stats and Wi-Fi
        self.status = Status(stop)
        right.append(self.status)
        right.append(self._clock())
        bar = Gtk.CenterBox(start_widget=left, center_widget=self.playing, end_widget=right)
        # with nothing playing there is no middle to guard: the names may use all the right side leaves free
        share = lambda *_: right.set_hexpand(self.playing.get_visible())
        self.playing.connect("notify::visible", share)
        share()
        self.window.set_child(bar)
        self._apply_prefs()
        self.prefs_watch = self._watch(docklib.prefs_path(os.environ), self._apply_prefs)

        self.switcher = Switcher(self, lambda: self.apps, self._fresh_groups)
        try:
            self.playing.player = media.Media(self.playing.show_state)
        except GLib.Error:
            pass  # no session bus: no player
        self.events = hypr.Events(self.refresh)
        self._reopen()
        self.installed = Gio.AppInfoMonitor.get()
        self.installed.connect("changed", lambda _m: self._reindex())
        self.refresh()
        self.window.present()

    # ---- what was open last time

    def _reopen(self):
        """Open what was open before the restart, then keep the list of what is open now."""
        self.session_file = session.path(os.environ)
        self.placing, self.save_due, self.ending = None, None, False
        self.keeping = not os.path.exists("/etc/heap-live")
        if not self.keeping:
            return
        try:  # logind says so before anything is closed
            self.logind = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self.logind.signal_subscribe(
                "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForShutdown",
                "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE,
                lambda *args: setattr(self, "ending", args[5].unpack()[0]))
        except GLib.Error:
            pass
        saved = session.load(self.session_file) if self.prefs["reopen_windows"] else []
        # what is open already (something that starts by itself) is not opened a second time
        already = docklib.group_windows(hypr.clients(), self.apps)
        saved = [entry for entry in saved if entry["app"] not in already]
        if session.first_start(os.environ) and saved:
            self.placing = session.Placing(saved)
            # one after another: an old computer starts them sooner that way
            for turn, app_id in enumerate(session.launches(saved, self.apps.installed)):
                GLib.timeout_add(2000 + 700 * turn, lambda a=app_id: hypr.launch(a) and False)
            GLib.timeout_add_seconds(90, self._placed)
        else:
            GLib.timeout_add_seconds(15, self._save_now)

    def _placed(self):
        self.placing = None
        GLib.timeout_add_seconds(15, self._save_now)
        return False

    def _save_soon(self):
        """A few quiet seconds after a change: windows closing as the session ends are not recorded."""
        if self.save_due:
            GLib.source_remove(self.save_due)
        self.save_due = GLib.timeout_add_seconds(5, self._save_changed)

    def _save_changed(self):
        self.save_due = None
        self._save(self.groups)
        return False

    def _save_now(self):
        """Every so often, for windows that were only moved or resized."""
        groups = docklib.group_windows(hypr.clients(), self.apps)
        if groups:  # nothing at all is saved only after a change, not because asking failed
            self._save(groups)
        return True

    def _save(self, groups):
        if self.keeping and not self.ending and not self.placing:
            session.save(self.session_file, session.snapshot(groups, self.apps.installed))

    # ---- looks

    def _load_style(self):
        display = Gdk.Display.get_default()
        base = Gtk.CssProvider()
        base.load_from_path(os.path.join(HERE, "style.css"))
        Gtk.StyleContext.add_provider_for_display(display, base, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        # the accent colour chosen in Settings, written by heap-theme
        path = os.path.join(GLib.get_user_config_dir(), "heap", "dock.css")
        colours = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(display, colours, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

        def load():
            if os.path.isfile(path):
                colours.load_from_path(path)

        load()
        self.theme_watch = self._watch(path, load)

    def _watch(self, path, changed):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        monitor.connect("changed", lambda *_: changed())
        return monitor

    def _clock(self):
        button = Gtk.Button(valign=Gtk.Align.CENTER)
        button.add_css_class("clock")
        # the calendar, and under it the notifications, which stay here until the history rolls over
        self.note_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        heading = Gtk.Label(label="Notifications", xalign=0)
        heading.add_css_class("heading")
        scroll = Gtk.ScrolledWindow(child=self.note_list, min_content_height=120, max_content_height=260,
                                    propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for widget in (Gtk.Calendar(), heading, scroll):
            column.append(widget)
        popover = Gtk.Popover(has_arrow=False, child=column)
        popover.add_css_class("panel")
        popover.set_parent(button)

        def open_clock(_b):
            self._load_notes()
            popover.popup()

        button.connect("clicked", open_clock)
        self.clock_popover = popover

        def tick():
            button.set_label(docklib.clock_text(time.localtime(), self.prefs))
            return True

        self.tick = tick
        self.prefs = docklib.load_prefs(docklib.prefs_path(os.environ))
        tick()
        GLib.timeout_add_seconds(1, tick)
        return button

    def _load_notes(self):
        def show(ok, out, _err):
            child = self.note_list.get_first_child()
            while child:
                nxt = child.get_next_sibling()
                self.note_list.remove(child)
                child = nxt
            found = notes.parse_history(out) if ok else []
            if not found:
                empty = Gtk.Label(label="No notifications", xalign=0)
                empty.add_css_class("dim-label")
                self.note_list.append(empty)
            for note in found:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                card.add_css_class("card")
                top = Gtk.Label(label=note["summary"] or note["app"], xalign=0, wrap=True, max_width_chars=34)
                top.add_css_class("heading")
                card.append(top)
                detail = note["body"] or note["app"]
                if detail and detail != top.get_label():
                    line = Gtk.Label(label=detail, xalign=0, wrap=True, max_width_chars=34, lines=3,
                                     ellipsize=Pango.EllipsizeMode.END)
                    line.add_css_class("dim-label")
                    card.append(line)
                self.note_list.append(card)

        command(["makoctl", "history"], show)

    # ---- the user's choices

    def _apply_prefs(self):
        self.prefs = docklib.load_prefs(docklib.prefs_path(os.environ))
        self.tick()
        self.playing.wanted = self.prefs["player"]
        self.playing.show_state(self.playing.state)
        self.status.battery.number = self.prefs["battery_percent"]
        self.status.battery.queue_draw()
        self.status.panel.reload()

    def _stop_recording(self):
        system.SWITCHES["record"].set(False, self.status.refresh)

    # ---- windows and apps

    def _reindex(self):
        self.apps = docklib.Apps(os.environ)
        self.shown = None
        self.refresh()

    def _fresh_groups(self):
        self.refresh()
        return self.groups

    def refresh(self):
        self.groups = docklib.group_windows(hypr.clients(), self.apps)
        items = docklib.dock_items(self.groups, self.seen, self.order)
        if items != self.shown:
            self.shown = items
            while (child := self.names.get_first_child()) is not None:
                self.names.remove(child)
            self.buttons = {}
            for app_id in items:
                self.buttons[app_id] = AppButton(self, app_id)
                self.names.append(self.buttons[app_id])
        if getattr(self, "placing", None):
            for address, entry in self.placing.match(self.groups):
                hypr.place(address, entry)
        if getattr(self, "keeping", False):
            self._save_soon()
        active = docklib.focused_app(self.groups)
        for app_id, button in self.buttons.items():
            button.show_state(self.groups.get(app_id, []), app_id == active)
        if active in self.buttons:
            GLib.idle_add(self._reveal, self.buttons[active])

    def _reveal(self, button):
        """With more names than fit, keep the one in use in sight."""
        ok, bounds = button.compute_bounds(self.names)
        if ok:
            self.scroller.get_hadjustment().clamp_page(bounds.get_x(), bounds.get_x() + bounds.get_width())
        return False

    def open_app(self, app_id):
        """A click on a name in the bar: bring the app's windows forward, or go through them."""
        self.refresh()
        windows = self.groups.get(app_id)
        if not windows:
            return  # closed in the meantime
        if docklib.focused_app(self.groups) == app_id:
            self.cycle_windows()
        else:
            for address in docklib.raise_order(windows):
                hypr.focus(address)

    def cycle_windows(self):
        self.refresh()
        active = docklib.focused_app(self.groups)
        address = docklib.next_window(self.groups.get(active, [])) if active else None
        if address:
            hypr.focus(address)
