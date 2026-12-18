"""Small drawn pieces of the dock."""
import math
import os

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

    Looked up by file in the generic icon folder: the icon theme's own "start-here" is an Apple.
    """
    env = os.environ if env is None else env
    fedora = os.path.exists("/usr/share/heapos/edition")
    relative = ("icons/hicolor/scalable/places/start-here.svg" if fedora
                else "icons/hicolor/scalable/apps/nix-snowflake.svg")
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

    WIDTH, BOLT = 34, 9

    def __init__(self):
        super().__init__(content_width=self.WIDTH, content_height=16, valign=Gtk.Align.CENTER)
        self.state = None
        self.number = True
        self.set_draw_func(self._draw)

    def set_state(self, state):
        self.state = state
        self.set_visible(state is not None)
        # room for the lightning bolt that shows while the battery is charging
        self.set_content_width(self.WIDTH + (self.BOLT if state and state["charging"] else 0))
        if state:
            self.set_tooltip_text("Battery %d%%. %s" % (state["percent"], docklib.battery_text(state)))
        self.queue_draw()

    def _bolt(self, cr, height):
        _bolt_path(cr, 0.5, 1, height - 2)
        cr.set_source_rgba(0.19, 0.69, 0.31, 0.98)
        cr.fill_preserve()
        ink(self, cr, 0.5)
        cr.set_line_width(0.6)
        cr.stroke()

    def _draw(self, _area, cr, width, height):
        if not self.state:
            return
        percent = self.state["percent"]
        if self.state["charging"]:
            self._bolt(cr, height)
            cr.translate(self.BOLT, 0)
            width -= self.BOLT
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
        if not self.number:
            return
        layout = self.create_pango_layout(str(percent))
        layout.set_font_description(Pango.FontDescription.from_string("Inter Bold 7.5"))
        text_width, text_height = layout.get_pixel_size()
        ink(self, cr)
        cr.move_to((body - text_width) / 2, (height - text_height) / 2)
        PangoCairo.show_layout(cr, layout)


def _bolt_path(cr, x, y, h):
    """A lightning bolt h tall, its top left corner at x, y."""
    w = h * 0.55
    for px, py in ((0.62, 0), (0, 0.56), (0.42, 0.56), (0.30, 1.0), (1.0, 0.40), (0.56, 0.40)):
        (cr.move_to if (px, py) == (0.62, 0) else cr.line_to)(x + px * w, y + py * h)
    cr.close_path()


class Marquee(Gtk.DrawingArea):
    """One line of text that scrolls when it does not fit."""

    def __init__(self, width):
        super().__init__(content_width=width, content_height=18, hexpand=True)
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
