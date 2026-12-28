"""Small drawn pieces of the dock."""
import math
import os
import shutil
import time

from gi.repository import GLib, Gtk, Pango, PangoCairo

import docklib


def rounded(cr, x, y, width, height, radius):
    radius = min(radius, width / 2, height / 2)
    cr.new_sub_path()
    cr.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
    cr.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
    cr.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
    cr.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    cr.close_path()


def ink(widget, cr, alpha=1.0):
    color = widget.get_color()
    cr.set_source_rgba(color.red, color.green, color.blue, color.alpha * alpha)


class Dots(Gtk.DrawingArea):
    """One dot for every open window, above the app's name."""

    def __init__(self):
        super().__init__(content_width=28, content_height=6)
        self.count = 0
        self.set_draw_func(self._draw)

    def set_count(self, count):
        if count != self.count:
            self.count = count
            self.queue_draw()

    def _draw(self, _area, cr, width, height):
        if not self.count:
            return
        spacing = 6
        start = (width - spacing * (self.count - 1)) / 2
        ink(self, cr, 0.85)
        for number in range(self.count):
            cr.arc(start + number * spacing, height / 2, 2, 0, 2 * math.pi)
            cr.fill()


def logo_file(env=None):
    """The logo of the distribution this is built on (Fedora's, or the Nix snowflake), or None.

    Fedora's comes with the bar: the system's own icon has a see-through "f" that turns dark on it.
    The snowflake is looked up by file in the generic icon folder: the icon theme's "start-here" is an Apple.
    """
    env = os.environ if env is None else env
    if os.path.exists("/usr/share/heapos/edition"):
        with open("/usr/share/heapos/edition", encoding="utf-8") as handle:
            if handle.read().startswith(("debian", "lite")):  # Lite is on Alpine, not Fedora
                return None  # HeapOS's own heap of stones
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "fedora-logo.svg")
    relative = "icons/hicolor/scalable/apps/nix-snowflake.svg"
    folders = (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    folders += ["/run/current-system/sw/share", "/usr/share"]
    for folder in folders:
        path = os.path.join(folder, relative)
        if folder and os.path.exists(path):
            return path
    return None


class Mark(Gtk.Box):
    """The corner logo. If the system has no logo icon, HeapOS's own small heap of stones."""

    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER)
        path = logo_file()
        if path:
            image = Gtk.Image.new_from_file(path)
            image.set_pixel_size(20)
            self.append(image)
        else:
            self.append(HeapMark())


class HeapMark(Gtk.DrawingArea):
    """A small heap of three stones."""

    def __init__(self):
        super().__init__(content_width=18, content_height=16)
        self.set_draw_func(self._draw)

    def _draw(self, _area, cr, width, height):
        ink(self, cr)
        for x, y, w in ((5, 1, 8), (2, 6, 14), (0, 11, 18)):
            rounded(cr, x, y, w, 4, 2)
            cr.fill()


class Battery(Gtk.DrawingArea):
    """A battery with the percentage written inside."""

    WIDTH, BOLT = 34, 7

    def __init__(self):
        super().__init__(content_width=self.WIDTH, content_height=16, valign=Gtk.Align.CENTER)
        self.state = None
        self.number = True
        self.set_draw_func(self._draw)

    def set_state(self, state):
        self.state = state
        self.set_visible(state is not None)
        # a little wider while charging: the lightning bolt sits inside, after the number
        self.set_content_width(self.WIDTH + (self.BOLT if state and state["charging"] else 0))
        if state:
            self.set_tooltip_text("Battery %d%%. %s" % (state["percent"], docklib.battery_text(state)))
        self.queue_draw()

    def _draw(self, _area, cr, width, height):
        if not self.state:
            return
        percent = self.state["percent"]
        body = width - 3
        rounded(cr, 0.5, 0.5, body - 1, height - 1, 4.5)
        ink(self, cr, 0.55)
        cr.set_line_width(1)
        cr.stroke()
        rounded(cr, body + 0.5, height / 2 - 3, 2.5, 6, 1.2)
        ink(self, cr, 0.55)
        cr.fill()
        if self.state["charging"] or self.state["full"]:
            cr.set_source_rgba(0.19, 0.69, 0.31, 0.95)
        elif percent <= 20:
            cr.set_source_rgba(0.85, 0.20, 0.17, 0.95)
        else:
            ink(self, cr, 0.28)
        inner = (body - 4) * percent / 100
        if inner > 0:
            rounded(cr, 2, 2, max(inner, 3), height - 4, 3)
            cr.fill()
        # the number and, while charging, the bolt to its right, centred together
        bolt = height - 6 if self.state["charging"] else 0
        layout, text_width, text_height = None, 0, 0
        if self.number:
            layout = self.create_pango_layout(str(percent))
            layout.set_font_description(Pango.FontDescription.from_string("Inter Bold 7.5"))
            text_width, text_height = layout.get_pixel_size()
        gap = 1 if layout and bolt else 0
        x = (body - text_width - gap - bolt * 0.55) / 2
        ink(self, cr)
        if layout:
            cr.move_to(x, (height - text_height) / 2)
            PangoCairo.show_layout(cr, layout)
        if bolt:
            cr.new_path()
            _bolt_path(cr, x + text_width + gap, (height - bolt) / 2, bolt)
            cr.fill()


def _bolt_path(cr, x, y, h):
    """A lightning bolt h tall, its top left corner at x, y."""
    w = h * 0.55
    for px, py in ((0.62, 0), (0, 0.56), (0.42, 0.56), (0.30, 1.0), (1.0, 0.40), (0.56, 0.40)):
        (cr.move_to if (px, py) == (0.62, 0) else cr.line_to)(x + px * w, y + py * h)
    cr.close_path()


class Marquee(Gtk.DrawingArea):
    """One line of text that scrolls when it does not fit."""

    def __init__(self, width):
        super().__init__(content_width=width, content_height=16, hexpand=True)
        self.text, self.start, self.timer, self.moving = "", 0.0, None, True
        self.set_draw_func(self._draw)

    def set_text(self, text):
        if text != self.text:
            self.text = text
            self.start = GLib.get_monotonic_time() / 1e6
            self.set_tooltip_text(text)
            self.queue_draw()

    def set_moving(self, moving):
        """A paused song's title holds still, and costs nothing."""
        if moving != self.moving:
            self.moving = moving
            self.start = GLib.get_monotonic_time() / 1e6
            self.queue_draw()

    def _tick(self):
        if not self.moving or not self.get_mapped():
            self.timer = None
            return False
        self.queue_draw()
        return True

    def _draw(self, _area, cr, width, height):
        layout = self.create_pango_layout(self.text)
        layout.set_font_description(Pango.FontDescription.from_string("Inter Medium 9.5"))
        text_width, text_height = layout.get_pixel_size()
        y = (height - text_height) / 2
        cr.rectangle(0, 0, width, height)
        cr.clip()
        ink(self, cr)
        if text_width <= width:
            cr.move_to(0, y)
            PangoCairo.show_layout(cr, layout)
            return
        elapsed = GLib.get_monotonic_time() / 1e6 - self.start if self.moving else 0
        offset = docklib.marquee_offset(elapsed, text_width, width)
        for x in (-offset, -offset + text_width + 40):
            cr.move_to(x, y)
            PangoCairo.show_layout(cr, layout)
        if self.moving and self.timer is None:
            self.timer = GLib.timeout_add(50, self._tick)


class Progress(Gtk.DrawingArea):
    """A thin bar showing how far the track is; click to jump."""

    def __init__(self, seek):
        super().__init__(content_width=60, content_height=8, hexpand=True, valign=Gtk.Align.CENTER)
        self.share = 0.0
        self.set_draw_func(self._draw)
        click = Gtk.GestureClick()
        click.connect("released", lambda _g, _n, x, _y: seek(max(0.0, min(1.0, x / max(1, self.get_width())))))
        self.add_controller(click)

    def set_share(self, share):
        self.share = max(0.0, min(1.0, share))
        self.queue_draw()

    def _draw(self, _area, cr, width, height):
        rounded(cr, 0, height / 2 - 1.5, width, 3, 1.5)
        ink(self, cr, 0.25)
        cr.fill()
        if self.share > 0:
            rounded(cr, 0, height / 2 - 1.5, max(3, width * self.share), 3, 1.5)
            ink(self, cr, 0.9)
            cr.fill()


def app_image(apps, app_id, size):
    """The app's icon from the icon theme, or from the file its entry names."""
    name = apps.icon(app_id)
    image = Gtk.Image.new_from_file(name) if name.startswith("/") else Gtk.Image.new_from_icon_name(name)
    if not name.startswith("/"):
        theme = Gtk.IconTheme.get_for_display(image.get_display())
        if not theme.has_icon(name):
            image.set_from_icon_name("application-x-executable")
    image.set_pixel_size(size)
    return image


def icon_button(icon, label, clicked, *classes):
    """A button showing only an icon, named for screen readers and tooltips."""
    button = Gtk.Button(icon_name=icon, tooltip_text=label, valign=Gtk.Align.CENTER)
    button.update_property([Gtk.AccessibleProperty.LABEL], [label])
    button.add_css_class("flat")
    for name in classes:
        button.add_css_class(name)
    button.connect("clicked", lambda _b: clicked())
    return button


class Hardware(Gtk.MenuButton):
    """Processor, memory and network speed at a glance; the rest one click away."""

    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER)
        self.add_css_class("hardware")
        # HeapOS's own chip and memory stick: icon themes have neither
        Gtk.IconTheme.get_for_display(self.get_display()).add_search_path(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons"))
        box = Gtk.Box(spacing=8)
        self.short = {}
        # the network label is only as wide as its text, so it sits as close to memory as memory does to the processor
        for key, icon, width in (("cpu", "heap-cpu-symbolic", 4),
                                 ("memory", "heap-memory-symbolic", 4), ("net", None, -1)):
            part = Gtk.Box(spacing=4)
            if icon:
                part.append(Gtk.Image.new_from_icon_name(icon))
            value = Gtk.Label(width_chars=width, xalign=0)
            value.add_css_class("numeric")
            part.append(value)
            box.append(part)
            self.short[key] = (part, value)
        self.set_child(box)
        self.set_tooltip_text("Processor, memory, network download and upload")
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Hardware"])

        grid = Gtk.Grid(row_spacing=8, column_spacing=24, margin_top=10, margin_bottom=10,
                        margin_start=12, margin_end=12)
        self.rows = {}
        for number, (key, name) in enumerate((("cpu", "Processor"), ("temp", "Temperature"), ("fan", "Fan"),
                                              ("memory", "Memory"), ("swap", "Swap"), ("disk", "Disk"),
                                              ("down", "Download"), ("up", "Upload"), ("load", "Load"),
                                              ("uptime", "On for"))):
            label = Gtk.Label(label=name, xalign=0)
            label.add_css_class("dim-label")
            value = Gtk.Label(xalign=1, hexpand=True, width_chars=18)
            value.add_css_class("numeric")
            grid.attach(label, 0, number, 1, 1)
            grid.attach(value, 1, number, 1, 1)
            self.rows[key] = (label, value)
        self.popover = Gtk.Popover(child=grid)
        self.set_popover(self.popover)
        self.times, self.net, self.at = docklib.cpu_times(), docklib.net_bytes(), time.monotonic()
        self.tick()
        GLib.timeout_add_seconds(2, self.tick)

    def show_row(self, key, text):
        for widget in self.rows[key]:
            widget.set_visible(text is not None)
        self.rows[key][1].set_label(text or "")

    def tick(self):
        times, net, now = docklib.cpu_times(), docklib.net_bytes(), time.monotonic()
        load = docklib.cpu_percent(self.times, times)
        rate = [max(0, b - a) / max(0.1, now - self.at) for a, b in zip(self.net, net)]
        self.times, self.net, self.at = times, net, now
        memory, degrees = docklib.memory(), docklib.temperature()
        self.short["cpu"][1].set_label("%d%%" % load)
        self.short["memory"][1].set_label("%d%%" % round(100 * memory["used"] / max(1, memory["total"])))
        self.short["net"][1].set_label("\u2193%s \u2191%s" % tuple(map(docklib.rate_text, rate)))
        if self.popover.get_visible() or not self.rows["cpu"][1].get_label():
            size = docklib.size_text
            disk = shutil.disk_usage("/")
            spinning = docklib.fans()
            self.show_row("cpu", "%d%% of %d cores" % (load, os.cpu_count() or 1))
            self.show_row("temp", None if degrees is None else "%d \u00b0C" % degrees)
            self.show_row("fan", "%d rpm" % max(spinning) if spinning else None)
            self.show_row("memory", "%s of %s" % (size(memory["used"]), size(memory["total"])))
            self.show_row("swap", "%s of %s" % (size(memory["swap_used"]), size(memory["swap_total"]))
                          if memory["swap_total"] else None)
            self.show_row("disk", "%s free of %s" % (size(disk.free), size(disk.total)))
            self.show_row("down", size(rate[0]) + "/s")
            self.show_row("up", size(rate[1]) + "/s")
            self.show_row("load", "%.2f  %.2f  %.2f" % os.getloadavg())
            up = int(time.clock_gettime(time.CLOCK_BOOTTIME))
            days, hours, minutes = up // 86400, up // 3600 % 24, up // 60 % 60
            self.show_row("uptime", ("%d d " % days if days else "") + "%d h %02d min" % (hours, minutes))
        return True
