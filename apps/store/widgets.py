"""Small building blocks: app icons, cards, rows."""
import zlib

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk, Pango  # noqa: E402

import appstream  # noqa: E402

TILE_COLORS = 6

CSS = """
.letter-tile { border-radius: 12px; color: white; font-weight: 800; }
.letter-tile.large { border-radius: 22px; font-size: 40px; }
.letter-tile.tile-0 { background: #3584e4; }
.letter-tile.tile-1 { background: #2a9d6f; }
.letter-tile.tile-2 { background: #9141ac; }
.letter-tile.tile-3 { background: #c64600; }
.letter-tile.tile-4 { background: #c0305a; }
.letter-tile.tile-5 { background: #5e5c64; }
.app-card { padding: 12px; }
.badge { font-size: 0.8em; font-weight: 700; padding: 1px 8px; border-radius: 99px;
         background: alpha(currentColor, 0.10); }
.badge.installed { color: @accent_color; }
.job-bar { padding: 10px 14px; }
"""


def load_css():
    provider = Gtk.CssProvider()
    provider.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def app_icon(app, appstream_dir, size=48):
    """The app's own icon if it is on disk, otherwise a coloured initial."""
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    for name in (app.icon, app.flathub):
        if name and theme.has_icon(name):
            image = Gtk.Image.new_from_icon_name(name)
            image.set_pixel_size(size)
            image.set_valign(Gtk.Align.CENTER)
            return image
    if app.flathub:
        path = appstream.icon_path(appstream_dir, app.flathub)
        if path:
            image = Gtk.Image.new_from_file(path)
            image.set_pixel_size(size)
            image.set_valign(Gtk.Align.CENTER)
            return image
    letter = next((c for c in app.name if c.isalnum()), "?").upper()
    tile = Gtk.Label(label=letter)
    tile.set_size_request(size, size)
    tile.set_halign(Gtk.Align.CENTER)
    tile.set_valign(Gtk.Align.CENTER)
    tile.add_css_class("letter-tile")
    tile.add_css_class("tile-%d" % (zlib.crc32(app.id.encode()) % TILE_COLORS))
    if size > 64:
        tile.add_css_class("large")
    return tile


def label(text, *classes, wrap=False, lines=0, selectable=False):
    widget = Gtk.Label(label=text, xalign=0)
    for name in classes:
        widget.add_css_class(name)
    if wrap:
        widget.set_wrap(True)
        widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if lines:
        widget.set_lines(lines)
        widget.set_ellipsize(Pango.EllipsizeMode.END)
    widget.set_selectable(selectable)
    return widget


def badge(text):
    widget = label(text, "badge")
    if text != "Included":
        widget.add_css_class("installed")
    widget.set_halign(Gtk.Align.START)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


def button(text, callback, *classes):
    widget = Gtk.Button(label=text)
    for name in classes:
        widget.add_css_class(name)
    widget.set_valign(Gtk.Align.CENTER)
    widget.connect("clicked", lambda _button: callback())
    return widget


def card(app, appstream_dir, state_text, on_open):
    widget = Gtk.Button()
    widget.add_css_class("card")
    widget.add_css_class("app-card")
    row = Gtk.Box(spacing=12)
    row.append(app_icon(app, appstream_dir, 48))
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True,
                   valign=Gtk.Align.CENTER)
    title = label(app.name, "heading", lines=1)
    title.set_max_width_chars(24)
    text.append(title)
    summary = label(app.summary, "caption", "dim-label", wrap=True, lines=2)
    summary.set_width_chars(24)
    summary.set_max_width_chars(30)
    text.append(summary)
    if state_text:
        text.append(badge("Included" if state_text == "Included" else "Installed"))
    row.append(text)
    widget.set_child(row)
    widget.set_tooltip_text(app.summary or app.name)
    widget.connect("clicked", lambda _button: on_open(app))
    return widget


def grid(cards):
    flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                       column_spacing=12, row_spacing=12, min_children_per_line=1,
                       max_children_per_line=3, valign=Gtk.Align.START)
    for item in cards:
        flow.append(item)
        item.get_parent().set_focusable(False)  # the button inside takes the focus
    return flow


def row(title, subtitle=""):
    """An ActionRow that shows text as it is, never as markup."""
    return Adw.ActionRow(use_markup=False, title=title, subtitle=subtitle)


def spinner(size=16):
    widget = Adw.Spinner()
    widget.set_size_request(size, size)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


def waiting(text):
    box = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, margin_top=18, margin_bottom=18)
    box.append(spinner(20))
    box.append(label(text, "dim-label"))
    return box


def column(spacing=18):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing,
                   margin_top=18, margin_bottom=24, margin_start=18, margin_end=18)


def banner(text):
    widget = label(text, wrap=True)
    widget.add_css_class("card")
    widget.add_css_class("app-card")
    widget.add_css_class("warning")
    return widget


def log_view(text):
    view = Gtk.TextView(editable=False, monospace=True, cursor_visible=False,
                        wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=8, bottom_margin=8,
                        left_margin=8, right_margin=8)
    view.get_buffer().set_text(text)
    scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True, min_content_height=220)
    scroll.set_child(view)
    return scroll, view
