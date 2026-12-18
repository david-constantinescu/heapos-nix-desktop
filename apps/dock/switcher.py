"""The Alt+Tab / Super+Tab switcher: apps, most recently used first; let go to switch."""
from gi.repository import Gdk, GLib, Gtk, Gtk4LayerShell as Layer

import docklib
import wm as hypr
from widgets import app_image

HELD = Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK
LET_GO = {Gdk.KEY_Alt_L, Gdk.KEY_Alt_R, Gdk.KEY_Super_L, Gdk.KEY_Super_R, Gdk.KEY_Meta_L, Gdk.KEY_Meta_R}


class Switcher:
    def __init__(self, application, apps, groups):
        """apps() and groups() give the installed apps and the open windows right now."""
        self.apps, self.groups = apps, groups
        self.order, self.index, self.cells, self.timer, self.waited = [], 0, [], None, 0
        self.window = Gtk.Window(application=application, title="Switch apps")
        self.window.add_css_class("switcher")
        Layer.init_for_window(self.window)
        Layer.set_namespace(self.window, "heap-switcher")
        Layer.set_layer(self.window, Layer.Layer.OVERLAY)
        Layer.set_keyboard_mode(self.window, Layer.KeyboardMode.EXCLUSIVE)
        self.box = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        self.box.add_css_class("switcher-box")
        self.name = Gtk.Label()
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        outer.add_css_class("switcher-card")
        outer.append(self.box)
        outer.append(self.name)
        self.window.set_child(outer)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._pressed)
        keys.connect("key-released", self._released)
        self.window.add_controller(keys)

    @property
    def open(self):
        return self.window.get_visible()

    def move(self, delta):
        if self.open:
            self.select(docklib.step(self.index, delta, len(self.order)))
            return
        groups = self.groups()
        self.order = docklib.switch_order(groups)
        if not self.order:
            return
        if len(self.order) == 1:
            self._activate(self.order[0])
            return
        self._fill()
        self.select(docklib.step(0, delta, len(self.order)))
        self.waited = 0
        self.window.present()
        self.timer = GLib.timeout_add(60, self._watch)

    def _fill(self):
        while (child := self.box.get_first_child()) is not None:
            self.box.remove(child)
        self.cells = []
        size = max(32, min(64, 1100 // len(self.order) - 24))
        for number, app_id in enumerate(self.order):
            cell = Gtk.Button()
            cell.add_css_class("flat")
            cell.add_css_class("cell")
            cell.set_child(app_image(self.apps(), app_id, size))
            cell.update_property([Gtk.AccessibleProperty.LABEL], [self.apps().name(app_id)])
            cell.connect("clicked", lambda _b, n=number: (self.select(n), self.commit()))
            self.box.append(cell)
            self.cells.append(cell)

    def select(self, index):
        self.index = index
        for number, cell in enumerate(self.cells):
            if number == index:
                cell.add_css_class("chosen")
            else:
                cell.remove_css_class("chosen")
        self.name.set_label(self.apps().name(self.order[index]))

    def _watch(self):
        """If the keys were let go before the switcher could hear it, switch anyway."""
        self.waited += 60
        if self.window.is_active():
            keyboard = self.window.get_display().get_default_seat().get_keyboard()
            if keyboard and not keyboard.get_modifier_state() & HELD:
                self.commit()
        elif self.waited > 1500:
            self.commit()
        return self.open

    def _pressed(self, _controller, key, _code, state):
        if key == Gdk.KEY_Escape:
            self.cancel()
        elif key in (Gdk.KEY_Return, Gdk.KEY_space):
            self.commit()
        elif key in (Gdk.KEY_Right, Gdk.KEY_Tab):
            self.move(1)
        elif key in (Gdk.KEY_Left, Gdk.KEY_ISO_Left_Tab):
            self.move(-1)
        else:
            return False
        return True

    def _released(self, _controller, key, _code, _state):
        if key in LET_GO:
            self.commit()

    def cancel(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        self.window.set_visible(False)

    def commit(self):
        if not self.open:
            return
        chosen = self.order[self.index]
        self.cancel()
        GLib.timeout_add(30, lambda: self._activate(chosen))

    def _activate(self, app_id):
        windows = self.groups().get(app_id) or []
        for address in docklib.raise_order(windows):
            hypr.focus(address)
        return False
