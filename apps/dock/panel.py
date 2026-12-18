"""The control center: switches, sliders and shortcuts, which the user can rearrange."""
import json

from gi.repository import Gdk, GLib, GObject, Gtk, Gtk4LayerShell as Layer, Pango

import controls
import docklib
import hypr
import system
from run import command
from widgets import icon_button

WIDTH = 336
BAR = 36  # the height of the bar it hangs from


def label(text, *classes, **options):
    options.setdefault("xalign", 0)
    widget = Gtk.Label(label=text, **options)
    for name in classes:
        widget.add_css_class(name)
    return widget


def wide_button(icon, title, clicked, *classes):
    """A card that is one button: a picture and a name."""
    button = Gtk.Button(hexpand=True)
    button.update_property([Gtk.AccessibleProperty.LABEL], [title])
    inside = Gtk.Box(spacing=8)
    picture = Gtk.Image.new_from_icon_name(icon)
    picture.set_size_request(32, 32)
    inside.append(picture)
    inside.append(label(title, "tile-title", ellipsize=Pango.EllipsizeMode.END, max_width_chars=13))
    button.set_child(inside)
    for name in ("tile", *classes):
        button.add_css_class(name)
    button.connect("clicked", lambda _b: clicked())
    return button


# ---------------------------------------------------------------- the controls as widgets

def round_toggle(control, changed):
    button = Gtk.ToggleButton(icon_name=control.icon, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER,
                              tooltip_text=control.title)
    button.update_property([Gtk.AccessibleProperty.LABEL], [control.title])
    button.add_css_class("round")
    return button, button.connect("toggled", lambda b: changed(b.get_active()))


class Tile(Gtk.Box):
    """A wide switch: round button, name and state, optionally a way to more."""

    def __init__(self, control, toggle, more=None):
        super().__init__(spacing=8, hexpand=True)
        self.add_css_class("tile")
        self.button, self.handler = round_toggle(control, toggle)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        texts.append(label(control.title, "tile-title", ellipsize=Pango.EllipsizeMode.END, max_width_chars=13))
        self.detail = label("", "dim", ellipsize=Pango.EllipsizeMode.END, max_width_chars=13)
        texts.append(self.detail)
        self.append(self.button)
        self.append(texts)
        if more:
            self.append(icon_button("go-next-symbolic", "%s settings" % control.title, more))

    def show_state(self, on, words):
        self.button.handler_block(self.handler)
        self.button.set_active(on)
        self.button.handler_unblock(self.handler)
        self.detail.set_label(words)


class Dot(Gtk.Box):
    """A small switch or button: a round button with its name under it."""

    def __init__(self, control, toggle=None, press=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        self.add_css_class("small")
        if toggle:
            self.button, self.handler = round_toggle(control, toggle)
        else:
            self.button = Gtk.Button(icon_name=control.icon, halign=Gtk.Align.CENTER, tooltip_text=control.title)
            self.button.update_property([Gtk.AccessibleProperty.LABEL], [control.title])
            self.button.add_css_class("round")
            self.button.connect("clicked", lambda _b: press())
            self.handler = None
        self.append(self.button)
        self.append(label(control.caption, "caption", xalign=0.5, ellipsize=Pango.EllipsizeMode.END,
                          max_width_chars=9))

    def show_state(self, on, words):
        if self.handler is not None:
            self.button.handler_block(self.handler)
            self.button.set_active(on)
            self.button.handler_unblock(self.handler)


class Slider(Gtk.Box):
    def __init__(self, control, changed, mute=None, more=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.add_css_class("card")
        head = Gtk.Box()
        head.append(label(control.title, "tile-title", hexpand=True))
        if more:
            head.append(icon_button("go-next-symbolic", "Choose the output", more))
        self.append(head)
        row = Gtk.Box(spacing=8)
        if mute:
            self.mute = icon_button(control.icon, "Mute %s" % control.title.lower(), mute)
            row.append(self.mute)
        else:
            self.mute = None
            self.picture = Gtk.Image.new_from_icon_name(control.icon)
            self.picture.set_size_request(28, 28)
            row.append(self.picture)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.scale.set_hexpand(True)
        self.scale.update_property([Gtk.AccessibleProperty.LABEL], [control.title])
        self.handler = self.scale.connect("value-changed", lambda s: changed(int(s.get_value())))
        row.append(self.scale)
        self.append(row)

    def show_value(self, percent, icon):
        if icon:
            if self.mute:
                self.mute.set_icon_name(icon)
            else:
                self.picture.set_from_icon_name(icon)
        if self.scale.get_state_flags() & Gtk.StateFlags.ACTIVE:
            return  # the user is dragging it
        self.scale.handler_block(self.handler)
        self.scale.set_value(percent)
        self.scale.handler_unblock(self.handler)


class BatteryCard(Gtk.Box):
    def __init__(self):
        super().__init__(spacing=10, hexpand=True)
        self.add_css_class("card")
        self.picture = Gtk.Image.new_from_icon_name("battery-symbolic")
        self.picture.set_size_request(28, 32)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.title = label("Battery", "tile-title")
        self.detail = label("", "dim", ellipsize=Pango.EllipsizeMode.END, max_width_chars=30)
        texts.append(self.title)
        texts.append(self.detail)
        self.append(self.picture)
        self.append(texts)

    def show_state(self, state):
        if state:
            level = 10 * round(state["percent"] / 10)
            charging = "-charging" if state["charging"] and level < 100 else ""
            self.picture.set_from_icon_name("battery-level-%d%s-symbolic" % (level, charging))
            self.title.set_label("Battery %d%%" % state["percent"])
            self.detail.set_label(docklib.battery_text(state))


# ---------------------------------------------------------------- the panel

class Catcher(Gtk.Window):
    """An invisible sheet over the screen, under the panel, while the panel is open.

    A click on it closes the panel. The compositor does not take the keyboard from a panel when the click
    lands on the window that already had the focus, so losing focus alone is not enough to notice a click
    elsewhere. The bar stays uncovered, so its buttons (and the one that opened the panel) still work."""

    def __init__(self, on_click):
        super().__init__(application=Gtk.Application.get_default(), decorated=False, title="")
        self.add_css_class("catcher")
        Layer.init_for_window(self)
        Layer.set_namespace(self, "heap-catcher")
        Layer.set_layer(self, Layer.Layer.TOP)
        for edge in (Layer.Edge.TOP, Layer.Edge.BOTTOM, Layer.Edge.LEFT, Layer.Edge.RIGHT):
            Layer.set_anchor(self, edge, True)
        Layer.set_margin(self, Layer.Edge.TOP, BAR)
        Layer.set_exclusive_zone(self, -1)
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.NONE)
        for button in (1, 2, 3):
            click = Gtk.GestureClick(button=button)
            click.connect("pressed", lambda *_: on_click())
            self.add_controller(click)


class Panel(Gtk.Window):
    """A panel that hangs from the bar at the right edge of the screen, touching the edge."""

    def __init__(self, status_changed, prefs_path):
        super().__init__(application=Gtk.Application.get_default(), decorated=False, resizable=False,
                         title="Control Center")
        self.add_css_class("panel")
        self.add_css_class("control-center")
        Layer.init_for_window(self)
        Layer.set_namespace(self, "heap-control")
        Layer.set_layer(self, Layer.Layer.OVERLAY)
        Layer.set_anchor(self, Layer.Edge.TOP, True)
        Layer.set_anchor(self, Layer.Edge.RIGHT, True)
        Layer.set_margin(self, Layer.Edge.TOP, BAR)
        Layer.set_exclusive_zone(self, -1)  # placed by the margin, whatever the bar reserves
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.ON_DEMAND)
        self.was_active = False
        self.catcher = None
        self.status_changed, self.prefs_path = status_changed, prefs_path
        self.layout = controls.clean_layout(docklib.load_prefs(prefs_path)["controls"])
        self.editing, self.selected, self.widgets, self.pages = False, None, {}, {}
        self.missing = system.not_here()

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, vhomogeneous=False)
        self.stack.set_size_request(WIDTH, -1)
        self.main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                           child=self.main)
        self.stack.add_named(self.scroller, "main")
        self.set_child(self.stack)
        self.connect("map", lambda _w: self._opened())
        self.connect("unmap", lambda _w: self._closed())
        # a click anywhere else takes the focus away, and that closes it, as does Escape
        self.connect("notify::is-active", self._focus_changed)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        # right-click for arranging the controls: a way in that takes no room in the panel
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", lambda *_: self._set_editing(True) if not self.editing else None)
        self.main.add_controller(click)

    def popup(self):
        if self.catcher is None:
            self.catcher = Catcher(self.popdown)
        self.catcher.present()
        self.present()

    def popdown(self):
        self.set_visible(False)
        if self.catcher is not None:
            self.catcher.set_visible(False)

    def toggle(self):
        if self.get_visible():
            self.popdown()
        else:
            self.popup()

    def edit_controls(self):
        """Open with the controls ready to arrange (Settings has a button for it)."""
        self.popup()
        GLib.idle_add(lambda: (self._set_editing(True), False)[1])

    def _focus_changed(self, *_args):
        if self.is_active():
            self.was_active = True
        elif self.was_active and self.get_visible():
            self.popdown()

    def _key(self, _controller, keyval, _keycode, _state):
        if keyval == Gdk.KEY_Escape:
            self.popdown()
            return True
        return False

    def reload(self):
        """The saved layout changed (Settings can put the usual one back)."""
        layout = controls.clean_layout(docklib.load_prefs(self.prefs_path)["controls"])
        if layout != self.layout:
            self.layout = layout
            if self.get_mapped():
                self._build()
                self.refresh()

    def _keep(self, layout):
        self.layout = layout
        docklib.save_prefs(self.prefs_path, {"controls": layout})
        self._build()

    # ---- opening

    def _opened(self):
        surface = self.get_surface()
        monitor = self.get_display().get_monitor_at_surface(surface) if surface else None
        height = monitor.get_geometry().height if monitor else 800
        self.scroller.set_max_content_height(height - BAR - 8)  # the rest scrolls
        self.was_active = False
        self.editing, self.selected = False, None
        self.stack.set_visible_child_name("main")
        self._build()
        self.refresh()

    def _closed(self):
        self.editing = False

    # ---- the main page

    def _build(self):
        while (child := self.main.get_first_child()) is not None:
            self.main.remove(child)
        self.widgets = {}
        grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
        cells = controls.pack(self.layout, self.missing)
        for name, column, row, width in cells:
            control = controls.BY_ID[name]
            widget = self._edit_cell(control, width) if self.editing else self._control(control, width)
            self.widgets[name] = widget
            grid.attach(widget, column, row, width, 1)
        # four columns of the same width even when no row is full
        last = 1 + max((cell[2] for cell in cells), default=0)
        for column in range(controls.COLUMNS):
            grid.attach(Gtk.Box(), column, last, 1, 1)
        self.main.append(grid)
        if self.editing:
            self._build_editor()
        # (arranging: right-click, or Settings > Dock & Control Center)

    def _control(self, control, width):
        name = control.id
        if name in system.SWITCHES:
            def switch(on):
                self._switch(name, on)

            if width == controls.SMALL:
                return Dot(control, toggle=switch)
            more = (lambda: self._open(name)) if name in ("wifi", "bluetooth") else None
            return Tile(control, switch, more)
        if name in system.LEVELS:
            level = system.LEVELS[name]

            def changed(percent):
                level.set(percent)
                self._status_soon()

            mute = (lambda: level.mute(self._later)) if level.mute else None
            more = (lambda: self._open("output")) if name == "sound" else None
            return Slider(control, changed, mute, more)
        if name == "battery":
            return BatteryCard()

        def press():
            self._leave(system.BUTTONS[name])

        if width == controls.SMALL:
            return Dot(control, press=press)
        return wide_button(control.icon, control.title, press)

    def refresh(self):
        """Ask the computer how everything on show stands."""
        if self.editing:
            return
        for name, widget in list(self.widgets.items()):
            self._read(name, widget)
        if "vpn" in self.missing and any(entry[0] == "vpn" for entry in self.layout["shown"]):
            self._read("vpn", None)  # one may have been set up since

    def _read(self, name, widget):
        def current():
            return widget is None or self.widgets.get(name) is widget

        def found(there):
            """A control that turns out not to exist leaves the panel; one that appears joins it."""
            if not current() or self.editing or there != (name in self.missing):
                return
            self.missing.symmetric_difference_update({name})
            self._build()
            self.refresh()

        if name in system.SWITCHES:
            def switched(on, words, there):
                if widget is not None and current():
                    widget.show_state(on, words)
                found(there)

            system.SWITCHES[name].read(switched)
        elif name in system.LEVELS:
            def level(percent, icon, there):
                if current():
                    widget.show_value(percent, icon)
                found(there)

            system.LEVELS[name].read(level)
        elif name == "battery":
            widget.show_state(docklib.battery())

    # ---- changing things

    def _later(self):
        GLib.timeout_add(700, lambda: (self.refresh(), self.status_changed(), False)[2])

    def _status_soon(self):
        GLib.timeout_add(300, lambda: (self.status_changed(), False)[1])

    def _switch(self, name, on):
        if name == "record" and on:
            self.popdown()  # not in the recording
        system.SWITCHES[name].set(on, self._later)

    def _leave(self, line):
        self.popdown()
        # after the panel has gone, so that it is not in a screenshot
        GLib.timeout_add(250, lambda: (hypr.run(line), False)[1])

    # ---- arranging

    def _set_editing(self, editing):
        self.editing, self.selected = editing, None
        self._build()
        if not editing:
            self.refresh()

    def _edit_cell(self, control, width):
        cell = Gtk.Overlay(hexpand=True)
        body = Gtk.Button()
        body.add_css_class("tile")
        body.add_css_class("editing")
        if control.id == self.selected:
            body.add_css_class("selected")
        inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, valign=Gtk.Align.CENTER)
        inside.append(Gtk.Image.new_from_icon_name(control.icon))
        small = width == controls.SMALL
        inside.append(label(control.caption if small else control.title, "caption", xalign=0.5,
                            ellipsize=Pango.EllipsizeMode.END, max_width_chars=9 if small else 24))
        body.set_child(inside)
        body.update_property([Gtk.AccessibleProperty.LABEL], ["Select %s" % control.title])
        body.connect("clicked", lambda _b: self._select(control.id))
        drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)  # before the button takes the press
        drag.connect("prepare", lambda _s, _x, _y, name=control.id:
                     Gdk.ContentProvider.new_for_value(GObject.Value(str, name)))
        body.add_controller(drag)
        drop = Gtk.DropTarget.new(str, Gdk.DragAction.MOVE)
        drop.connect("drop", lambda _t, name, _x, _y, onto=control.id: self._dropped(name, onto))
        body.add_controller(drop)
        cell.set_child(body)
        remove = icon_button("list-remove-symbolic", "Remove %s" % control.title,
                             lambda: self._keep(controls.remove(self.layout, control.id)), "badge")
        remove.set_halign(Gtk.Align.END)
        remove.set_valign(Gtk.Align.START)
        cell.add_overlay(remove)
        return cell

    def _dropped(self, name, onto):
        # after the drop is over: the widgets it happened on are about to be replaced
        GLib.idle_add(lambda: (self._keep(controls.drop(self.layout, name, onto)), False)[1])
        return True

    def _select(self, name):
        self.selected = None if self.selected == name else name
        self._build()

    def _build_editor(self):
        chosen = self.selected

        def move(delta):
            self._keep(controls.move(self.layout, chosen, delta, self.missing))

        self.main.append(label("Drag to rearrange, or select one and use these.", "dim", xalign=0.5,
                               wrap=True, max_width_chars=40))
        bar = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        earlier = icon_button("go-previous-symbolic", "Move earlier", lambda: move(-1), "edit")
        later = icon_button("go-next-symbolic", "Move later", lambda: move(1), "edit")
        size = Gtk.Button(label="Resize")
        size.add_css_class("edit")
        size.connect("clicked", lambda _b: self._keep(controls.resize(self.layout, chosen)))
        for button in (earlier, later, size):
            button.set_sensitive(chosen is not None)
            bar.append(button)
        size.set_sensitive(chosen is not None and len(controls.BY_ID[chosen].sizes) > 1)
        self.main.append(bar)
        available = [n for n in self.layout["hidden"] if n not in self.missing or n == "vpn"]
        if available:
            self.main.append(label("Add controls", "tile-title"))
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=2,
                               min_children_per_line=2, homogeneous=True, column_spacing=6, row_spacing=6)
            for name in available:
                control = controls.BY_ID[name]
                flow.append(wide_button(control.icon, control.title,
                                        lambda n=name: self._keep(controls.add(self.layout, n)), "add"))
            self.main.append(flow)
        foot = Gtk.Box(spacing=8, homogeneous=True)
        for text, action, extra in (("Restore Defaults", lambda: self._keep(controls.default_layout()), "edit"),
                                    ("Done", lambda: self._set_editing(False), "done")):
            button = Gtk.Button(label=text)
            button.add_css_class(extra)
            button.connect("clicked", lambda _b, a=action: a())
            foot.append(button)
        self.main.append(foot)

    # ---- the pages behind the arrows

    def _open(self, name):
        if name not in self.pages:
            build = {"wifi": self._wifi_page, "bluetooth": self._bluetooth_page, "output": self._output_page}
            self.pages[name] = build[name]()
            self.stack.add_named(self.pages[name]["widget"], name)
        self.stack.set_visible_child_name(name)
        self.pages[name]["note"].set_label("")
        self.pages[name]["load"]()

    def _list_page(self, title, last, last_line, chosen):
        """A page with a list: {widget, list, note, spinner}. chosen(row) when a row is pressed."""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head = Gtk.Box(spacing=8)
        head.append(icon_button("go-previous-symbolic", "Back", lambda: self.stack.set_visible_child_name("main")))
        head.append(label(title, "tile-title", hexpand=True))
        spinner = Gtk.Spinner()
        head.append(spinner)
        page.append(head)
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.add_css_class("card")
        rows.connect("row-activated", lambda _l, row: chosen(row))
        page.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, max_content_height=300,
                                       propagate_natural_height=True, child=rows))
        note = label("", "dim", wrap=True, max_width_chars=36)
        page.append(note)
        more = Gtk.Button(label=last)
        more.add_css_class("edit")
        more.connect("clicked", lambda _b: self._leave(last_line))
        page.append(more)
        return {"widget": page, "list": rows, "note": note, "spinner": spinner}

    @staticmethod
    def _row(icon, text, marks=(), **data):
        row = Gtk.ListBoxRow()
        row.data = data
        box = Gtk.Box(spacing=8)
        box.append(Gtk.Image.new_from_icon_name(icon))
        box.append(label(text, hexpand=True, ellipsize=Pango.EllipsizeMode.END, max_width_chars=28))
        for mark in marks:
            box.append(Gtk.Image.new_from_icon_name(mark))
        row.set_child(box)
        return row

    def _wifi_page(self):
        page = self._list_page("Wi-Fi networks", "Network Settings…", "uwsm app -- nm-connection-editor",
                               lambda row: self._join(row.data["ssid"]))
        page["load"] = lambda: self._scan("auto")
        return page

    def _scan(self, rescan):
        page = self.pages["wifi"]
        page["spinner"].start()

        def show(ok, out, err):
            page["spinner"].stop()
            page["list"].remove_all()
            found = docklib.parse_wifi(out)
            for network in found:
                marks = (["network-wireless-encrypted-symbolic"] if network["secure"] else []) + (
                    ["object-select-symbolic"] if network["active"] else [])
                page["list"].append(self._row(
                    "network-wireless-signal-%s-symbolic" % docklib.signal_level(network["signal"]),
                    network["ssid"], marks, ssid=network["ssid"]))
            if not found:
                page["note"].set_label(err.strip() if not ok else "No networks found. Is Wi-Fi on?")

        command(["nmcli", "-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list", "--rescan", rescan],
                show)

    def _join(self, ssid):
        page = self.pages["wifi"]
        page["spinner"].start()
        page["note"].set_label("Connecting to %s…" % ssid)

        def done(ok, _out, err):
            page["spinner"].stop()
            page["note"].set_label("Connected to %s." % ssid if ok else
                                   "Could not connect to %s. %s" % (ssid, err.strip().replace("Error: ", "")))
            self._scan("no")
            self.status_changed()

        # a network that needs a password brings up NetworkManager's own password window
        command(["nmcli", "device", "wifi", "connect", ssid], done)

    def _bluetooth_page(self):
        page = self._list_page("Bluetooth devices", "Bluetooth Settings…", "uwsm app -- blueman-manager",
                               lambda row: self._connect(**row.data))
        page["load"] = self._devices
        return page

    def _devices(self):
        page = self.pages["bluetooth"]

        def paired(_ok, listing, _e):
            def connected(_ok2, now, _e2):
                page["list"].remove_all()
                found = [line.split(" ", 2) for line in listing.splitlines() if line.startswith("Device ")]
                for _word, address, name in found:
                    on = address in now
                    page["list"].append(self._row("bluetooth-active-symbolic", name,
                                                  ["object-select-symbolic"] if on else [],
                                                  address=address, name=name, on=on))
                if not found:
                    page["note"].set_label("No paired devices. Pair one in Bluetooth Settings.")

            command(["bluetoothctl", "devices", "Connected"], connected)

        command(["bluetoothctl", "devices", "Paired"], paired)

    def _connect(self, address, name, on):
        page = self.pages["bluetooth"]
        page["spinner"].start()
        page["note"].set_label("%s %s…" % ("Disconnecting" if on else "Connecting to", name))

        def done(ok, _out, _err):
            page["spinner"].stop()
            page["note"].set_label("" if ok else "That did not work. Is the device on and nearby?")
            self._devices()
            self.status_changed()

        command(["bluetoothctl", "disconnect" if on else "connect", address], done)

    def _output_page(self):
        page = self._list_page("Sound output", "Sound Settings…", "uwsm app -- heap-settings --page sound",
                               lambda row: self._use_output(row.data["sink"]))
        page["load"] = self._outputs
        return page

    def _outputs(self):
        page = self.pages["output"]

        def sinks(_ok, out, _e):
            def default(_ok2, current, _e2):
                page["list"].remove_all()
                try:
                    found = [(s["name"], s.get("description") or s["name"]) for s in json.loads(out)]
                except (ValueError, KeyError, TypeError):
                    found = []
                for sink, description in found:
                    page["list"].append(self._row("audio-speakers-symbolic", description,
                                                  ["object-select-symbolic"] if sink == current.strip() else [],
                                                  sink=sink))
                if not found:
                    page["note"].set_label("No sound output was found.")

            command(["pactl", "get-default-sink"], default)

        command(["pactl", "--format=json", "list", "sinks"], sinks)

    def _use_output(self, sink):
        command(["pactl", "set-default-sink", sink], lambda *_: (self._outputs(), self.status_changed()))
