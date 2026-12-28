"""Preview, laid out and behaving like the one on a Mac: pictures and PDFs, a sidebar of pages, zoom, markup."""
import os
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

import document  # noqa: E402

APP = "org.heapos.Preview"
BUS = "org.gnome.NautilusPreviewer"
POINT = 96 / 72  # a PDF point on screen at 100%
THUMB = 112
TOOLS = (("select", "heap-select-symbolic", "Select text"),
         ("highlight", "heap-highlight-symbolic", "Highlight"),
         ("draw", "document-edit-symbolic", "Draw"),
         ("line", "heap-line-symbolic", "Line"),
         ("arrow", "heap-arrow-symbolic", "Arrow"),
         ("rectangle", "heap-rectangle-symbolic", "Rectangle"),
         ("oval", "heap-oval-symbolic", "Oval"),
         ("text", "heap-text-symbolic", "Text"),
         ("crop", "heap-crop-symbolic", "Crop"))
CSS = """
.preview-canvas { background: alpha(@window_fg_color, 0.06); }
.preview-page { box-shadow: 0 1px 6px alpha(black, 0.35); }
.preview-thumb { padding: 6px; border-radius: 8px; }
.preview-thumb.current { background: @accent_bg_color; color: @accent_fg_color; }
.preview-markup { padding: 4px 8px; }
"""


def quick_look(uri, call=None):
    """Kinds of file Preview has no viewer for go to the same panel Space opens in Files."""
    if call is None:
        call = Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync
    call(BUS, "/org/gnome/NautilusPreviewer", BUS + "2", "ShowFile", GLib.Variant("(ssbs)", (uri, "", False, "")),
         None, Gio.DBusCallFlags.NONE, 15000, None)


def button(icon, tooltip, clicked=None, toggle=False):
    made = (Gtk.ToggleButton if toggle else Gtk.Button)(icon_name=icon, tooltip_text=tooltip)
    made.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
    if clicked:
        made.connect("toggled" if toggle else "clicked", clicked)
    return made


class Sheet(Gtk.DrawingArea):
    """A page on screen. It paints only while it is in sight, so long documents open at once."""

    def __init__(self, window, page, scale, scroller, thumb=False):
        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.window, self.page, self.scale, self.scroller, self.thumb = window, page, scale, scroller, thumb
        self.painted = False
        width, height = page.view_size()
        self.set_content_width(max(1, round(width * scale)))
        self.set_content_height(max(1, round(height * scale)))
        self.add_css_class("preview-page")
        self.set_draw_func(self.paint)
        if not thumb:
            drag = Gtk.GestureDrag()
            drag.connect("drag-begin", self.begin)
            drag.connect("drag-update", self.update)
            drag.connect("drag-end", self.end)
            self.add_controller(drag)
            self.set_cursor_from_name("text" if page.pdf else "default")

    def in_sight(self):
        found, rect = self.compute_bounds(self.scroller)
        if not found:
            return True
        top = rect.get_y()
        return top < self.scroller.get_height() + 200 and top + rect.get_height() > -200

    def paint(self, _area, cr, width, height):
        self.painted = self.in_sight()
        if not self.painted:
            cr.set_source_rgb(1, 1, 1)
            cr.paint()
            return
        self.page.draw(cr, self.scale)
        if self.thumb:
            return
        cr.save()
        cr.transform(self.page.matrix(self.scale))
        for colour, rects in (((1.0, 0.8, 0.0, 0.4), self.window.matches.get(self.page, [])),
                              ((0.04, 0.52, 1.0, 0.3), self.window.selected_rects(self.page))):
            cr.set_source_rgba(*colour)
            for rect in rects:
                cr.rectangle(*rect)
            cr.fill()
        if self.window.pending and self.window.pending[0] is self.page:
            mark = self.window.pending[1]
            if mark["kind"] == "crop":
                cr.set_source_rgb(0.04, 0.52, 1.0)
                cr.set_line_width(1.5 / self.scale)
                cr.set_dash([6 / self.scale])
                cr.rectangle(*document.bounds(mark["points"]))
                cr.stroke()
            else:
                document.draw_mark(cr, mark)
        cr.restore()

    def begin(self, gesture, x, y):
        self.start = (x, y)
        window, point = self.window, self.page.to_page(self.scale, x, y)
        tool = window.tool
        window.selection, window.pending = None, None
        if tool in ("select", "highlight"):
            letter = self.page.letter_at(*point)
            if letter is not None:
                window.selection = [self.page, letter, letter]
        elif tool == "text":
            window.ask_text(self, x, y, point)
        else:
            window.pending = (self.page, {"kind": tool, "color": window.colour(), "width": window.line_width(self.page),
                                          "points": [point]})
        window.redraw()

    def update(self, _gesture, dx, dy):
        window = self.window
        point = self.page.to_page(self.scale, self.start[0] + dx, self.start[1] + dy)
        if window.selection:
            letter = self.page.letter_at(*point)
            if letter is not None:
                window.selection[2] = letter
        elif window.pending:
            points = window.pending[1]["points"]
            if window.tool == "draw":
                points.append(point)
            elif window.tool in ("line", "arrow"):
                points[1:] = [point]
            else:  # two corners, turned with the page
                points[1:] = [point]
        self.queue_draw()

    def end(self, _gesture, dx, dy):
        window = self.window
        if window.selection and window.tool == "highlight" and (dx or dy):
            rects = window.selected_rects(self.page)
            window.selection = None
            window.change(lambda: self.page.marks.append(
                {"kind": "highlight", "color": (1, 1, 0), "width": 1, "rects": rects}), rebuild=False)
        elif window.pending:
            page, mark = window.pending
            window.pending = None
            if len(mark["points"]) < 2 or (abs(dx) < 3 and abs(dy) < 3):
                self.queue_draw()
            elif mark["kind"] == "crop":
                x, y, w, h = document.bounds(mark["points"])
                bx, by, bw, bh = page.box
                left, top = max(x, bx), max(y, by)
                crop = (left, top, min(x + w, bx + bw) - left, min(y + h, by + bh) - top)
                if crop[2] >= 1 and crop[3] >= 1:
                    window.change(lambda: setattr(page, "crop", crop))
                    window.tool_buttons["select"].set_active(True)
            else:
                window.change(lambda: page.marks.append(mark), rebuild=False)


class Window(Adw.ApplicationWindow):
    def __init__(self, app, paths):
        super().__init__(application=app, default_width=980, default_height=720, title="preview")
        self.documents, self.current, self.page_index = [], None, 0
        self.zoom = None  # None: fit
        self.tool, self.selection, self.pending, self.matches, self.match_list = "select", None, None, {}, []
        self.sheets, self.thumbs = [], []
        self.build()
        for path in paths:
            self.add_file(path)
        self.connect("close-request", self.on_close)

    # ------------------------------------------------------------ layout
    def build(self):
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons"))
        self.title_widget = Adw.WindowTitle()
        header = Adw.HeaderBar(title_widget=self.title_widget, decoration_layout="close:")
        header.add_css_class("keep")  # HeapOS hides header bars that do not ask to stay
        self.sidebar_button = button("sidebar-show-symbolic", "Show or hide the sidebar", toggle=True)
        self.sidebar_button.connect("toggled", lambda b: self.split.set_show_sidebar(b.get_active()))
        header.pack_start(self.sidebar_button)

        menu = Gio.Menu()
        for section in ((("Open…", "open"), ("Save", "save"), ("Export…", "export"), ("Print…", "print")),
                        (("Undo", "undo"), ("Copy", "copy"), ("Rotate Left", "left"), ("Rotate Right", "right"),
                         ("Adjust Size…", "size")),
                        (("Insert Pages from File…", "insert"), ("Delete Page", "delete"), ("Move Page Up", "up"),
                         ("Move Page Down", "down")),
                        (("Actual Size", "actual"), ("Zoom to Fit", "fit"), ("Show Inspector", "info"))):
            part = Gio.Menu()
            for title, name in section:
                part.append(title, "win." + name)
            menu.append_section(None, part)
        more = Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu, tooltip_text="More")
        header.pack_end(more)
        self.search = Gtk.SearchEntry(placeholder_text="Search", width_chars=14)
        self.search.connect("search-changed", lambda e: self.find(e.get_text()))
        self.search.connect("activate", lambda _e: self.next_match(1))
        self.search.connect("stop-search", lambda e: (e.set_text(""), self.canvas.grab_focus()))
        header.pack_end(self.search)
        self.markup_button = button("document-edit-symbolic", "Show the markup toolbar", toggle=True)
        self.markup_button.connect("toggled", self.on_markup)
        header.pack_end(self.markup_button)
        header.pack_end(button("object-rotate-left-symbolic", "Rotate left", lambda _b: self.rotate(-90)))
        zooming = Gtk.Box()
        zooming.add_css_class("linked")
        zooming.append(button("zoom-out-symbolic", "Zoom out", lambda _b: self.set_zoom(self.scale_now() / 1.25)))
        zooming.append(button("zoom-in-symbolic", "Zoom in", lambda _b: self.set_zoom(self.scale_now() * 1.25)))
        header.pack_end(zooming)
        header.pack_end(button("help-about-symbolic", "Show the inspector", lambda _b: self.inspect()))

        self.markup = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        self.markup.add_css_class("preview-markup")
        self.tool_buttons = {}
        for name, icon, title in TOOLS:
            made = button(icon, title, toggle=True)
            made.connect("toggled", self.on_tool, name)
            if self.tool_buttons:
                made.set_group(self.tool_buttons["select"])
            made.add_css_class("flat")
            self.tool_buttons[name] = made
            self.markup.append(made)
        self.tool_buttons["select"].set_active(True)
        rgba = Gdk.RGBA()
        rgba.parse("#ff3b30")
        self.colour_button = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), rgba=rgba,
                                                   tooltip_text="Colour")
        self.markup.append(self.colour_button)
        self.weight = Gtk.DropDown.new_from_strings(["Thin", "Medium", "Thick"])
        self.weight.set_selected(1)
        self.weight.set_tooltip_text("Line and text size")
        self.markup.append(self.weight)
        self.markup.set_visible(False)

        self.canvas_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_top=14, margin_bottom=14,
                                  margin_start=14, margin_end=14, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.canvas = Gtk.ScrolledWindow(hexpand=True, vexpand=True, child=self.canvas_box, focusable=True)
        self.canvas.add_css_class("preview-canvas")
        self.canvas.get_vadjustment().connect("value-changed", self.on_scroll)
        self.canvas.get_hadjustment().connect("notify::page-size", lambda *_a: self.on_resize())
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self.on_wheel)
        self.canvas.add_controller(wheel)
        pinch = Gtk.GestureZoom()
        pinch.connect("begin", lambda *_a: setattr(self, "pinch_from", self.scale_now()))
        pinch.connect("scale-changed", lambda _g, factor: self.set_zoom(self.pinch_from * factor))
        self.canvas.add_controller(pinch)

        self.thumb_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=8)
        self.side = Gtk.ScrolledWindow(child=self.thumb_box, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.side.get_vadjustment().connect("value-changed", lambda _a: self.wake(self.thumbs))
        self.split = Adw.OverlaySplitView(sidebar=self.side, content=self.canvas, min_sidebar_width=160,
                                          max_sidebar_width=180, show_sidebar=False)
        view = Adw.ToolbarView(content=self.split)
        view.add_top_bar(header)
        view.add_top_bar(self.markup)
        self.toast = Adw.ToastOverlay(child=view)
        self.set_content(self.toast)

        for name, keys, act in (
                ("open", ["<ctrl>o"], self.open_dialog), ("save", ["<ctrl>s"], self.save),
                ("export", ["<ctrl><shift>s"], self.export), ("print", ["<ctrl>p"], self.print),
                ("undo", ["<ctrl>z"], self.undo), ("copy", ["<ctrl>c"], self.copy),
                ("left", ["<ctrl>l"], lambda: self.rotate(-90)), ("right", ["<ctrl>r"], lambda: self.rotate(90)),
                ("size", [], self.adjust_size), ("insert", [], self.insert_pages), ("delete", [], self.delete_page),
                ("up", [], lambda: self.move_page(-1)), ("down", [], lambda: self.move_page(1)),
                ("actual", ["<ctrl>0"], lambda: self.set_zoom(1)), ("fit", ["<ctrl>9"], lambda: self.set_zoom(None)),
                ("info", ["<ctrl>i"], self.inspect), ("zoom-in", ["<ctrl>plus", "<ctrl>equal"],
                                                      lambda: self.set_zoom(self.scale_now() * 1.25)),
                ("zoom-out", ["<ctrl>minus"], lambda: self.set_zoom(self.scale_now() / 1.25)),
                ("find", ["<ctrl>f"], lambda: self.search.grab_focus()), ("close", ["<ctrl>w"], self.close),
                ("crop", ["<ctrl>k"], self.start_crop)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, act=act: act())
            self.add_action(action)
            self.get_application().set_accels_for_action("win." + name, keys)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _t, files, _x, _y: [self.add_file(f.get_path()) for f in files.get_files()] and True)
        self.add_controller(drop)

    # ------------------------------------------------------------ files and pages
    def add_file(self, path):
        for doc in self.documents:
            if doc.path == os.path.abspath(path):
                return self.show_document(doc)
        try:
            doc = document.Document(path)
            if not doc.pages:
                raise ValueError("It has no pages.")
        except (GLib.Error, OSError, ValueError) as error:
            self.say("Could not open %s: %s" % (os.path.basename(path), getattr(error, "message", error)))
            return
        self.documents.append(doc)
        if len(self.documents) > 1 or len(doc.pages) > 1:
            self.sidebar_button.set_active(True)
        if self.current is None:
            self.show_document(doc)
        else:
            self.build_sidebar()

    def show_document(self, doc, index=0):
        self.current, self.page_index = doc, max(0, min(index, len(doc.pages) - 1))
        self.selection, self.pending = None, None
        self.find(self.search.get_text())
        self.build_sidebar()
        self.build_canvas()
        GLib.idle_add(self.scroll_to_page)

    def fit_scale(self):
        page = self.current.pages[self.page_index]
        width, height = page.view_size()
        room_w = max(200, (self.canvas.get_width() or 800) - 28)
        room_h = max(200, (self.canvas.get_height() or 620) - 28)
        if self.current.is_pdf:
            return min(room_w / width, POINT * 1.5)  # a PDF fills the width, a picture fits whole
        return min(room_w / width, room_h / height, 1.0)

    def scale_now(self):
        if self.zoom is None:
            return self.fit_scale()
        return self.zoom * (POINT if self.current and self.current.is_pdf else 1)

    def set_zoom(self, scale):
        if not self.current:
            return
        if scale is not None:
            unit = POINT if self.current.is_pdf else 1
            scale = max(0.05, min(8.0, scale if scale != 1 else unit)) / unit
        self.zoom = scale
        self.build_canvas()

    def build_canvas(self):
        while self.canvas_box.get_first_child():
            self.canvas_box.remove(self.canvas_box.get_first_child())
        self.sheets = []
        if not self.current:
            return
        scale = self.scale_now()
        self.built_for = (self.canvas.get_width(), self.canvas.get_height())
        for page in self.current.pages:
            sheet = Sheet(self, page, scale, self.canvas)
            self.canvas_box.append(sheet)
            self.sheets.append(sheet)
        self.retitle()

    def build_sidebar(self):
        while self.thumb_box.get_first_child():
            self.thumb_box.remove(self.thumb_box.get_first_child())
        self.thumbs = []
        for doc in self.documents:
            for index, page in enumerate(doc.pages):
                width, height = page.view_size()
                sheet = Sheet(self, page, min(THUMB / width, THUMB * 1.3 / height), self.side, thumb=True)
                cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, halign=Gtk.Align.CENTER)
                cell.add_css_class("preview-thumb")
                cell.append(sheet)
                caption = str(index + 1) if doc.is_pdf else doc.name
                cell.append(Gtk.Label(label=caption, ellipsize=3, max_width_chars=14))
                if doc is self.current and (index == self.page_index or not doc.is_pdf):
                    cell.add_css_class("current")
                click = Gtk.GestureClick()
                click.connect("released", lambda _g, _n, _x, _y, d=doc, i=index: self.go(d, i))
                cell.add_controller(click)
                self.thumb_box.append(cell)
                self.thumbs.append(sheet)
                sheet.cell, sheet.doc, sheet.index = cell, doc, index

    def go(self, doc, index):
        if doc is not self.current:
            return self.show_document(doc, index)
        self.page_index = max(0, min(index, len(doc.pages) - 1))
        self.mark_current()
        self.retitle()
        self.scroll_to_page()

    def mark_current(self):
        for sheet in self.thumbs:
            here = sheet.doc is self.current and (sheet.index == self.page_index or not sheet.doc.is_pdf)
            (sheet.cell.add_css_class if here else sheet.cell.remove_css_class)("current")

    def step(self, by):
        """Arrow keys: the next page, or past the end of a file the next file."""
        if not self.current:
            return
        target = self.page_index + by
        if 0 <= target < len(self.current.pages):
            return self.go(self.current, target)
        other = self.documents.index(self.current) + by
        if 0 <= other < len(self.documents):
            doc = self.documents[other]
            self.show_document(doc, 0 if by > 0 else len(doc.pages) - 1)

    def scroll_to_page(self):
        if self.sheets and self.page_index < len(self.sheets):
            found, rect = self.sheets[self.page_index].compute_bounds(self.canvas_box)
            if found:
                self.canvas.get_vadjustment().set_value(rect.get_y())
        return False

    def on_scroll(self, adjustment):
        self.wake(self.sheets)
        middle = adjustment.get_value() + adjustment.get_page_size() / 3
        for index, sheet in enumerate(self.sheets):
            found, rect = sheet.compute_bounds(self.canvas_box)
            if found and rect.get_y() + rect.get_height() >= middle:
                if index != self.page_index:
                    self.page_index = index
                    self.mark_current()
                    self.retitle()
                break

    def wake(self, sheets):
        for sheet in sheets:
            if not sheet.painted and sheet.in_sight():
                sheet.queue_draw()

    def redraw(self):
        for sheet in self.sheets:
            sheet.queue_draw()

    def on_resize(self):
        if self.current and self.zoom is None and getattr(self, "built_for", None) != (
                self.canvas.get_width(), self.canvas.get_height()):
            GLib.idle_add(lambda: self.build_canvas() and False)

    def retitle(self):
        doc = self.current
        if not doc:
            return
        self.title_widget.set_title(doc.name + (" — Edited" if doc.changed else ""))
        pages = len(doc.pages)
        if doc.is_pdf:
            self.title_widget.set_subtitle("Page %d of %d" % (self.page_index + 1, pages))
        else:
            width, height = (round(v) for v in doc.pages[0].view_size())
            self.title_widget.set_subtitle("%d × %d" % (width, height))
        self.set_title(doc.name)

    # ------------------------------------------------------------ changes
    def change(self, act, rebuild=True):
        self.current.remember()
        act()
        self.after_change(rebuild)

    def after_change(self, rebuild=True):
        if rebuild:
            self.page_index = min(self.page_index, len(self.current.pages) - 1)
            self.build_canvas()
        else:
            self.redraw()
        self.build_sidebar()
        self.retitle()

    def rotate(self, by):
        if self.current:
            page = self.current.pages[self.page_index]
            self.change(lambda: setattr(page, "rotation", (page.rotation + by) % 360))

    def undo(self):
        if self.current and self.current.undo():
            self.after_change()

    def delete_page(self):
        doc = self.current
        if doc and doc.is_pdf and len(doc.pages) > 1:
            self.change(lambda: doc.pages.pop(self.page_index))

    def move_page(self, by):
        doc = self.current
        target = self.page_index + by
        if doc and doc.is_pdf and 0 <= target < len(doc.pages):
            def swap():
                doc.pages[self.page_index], doc.pages[target] = doc.pages[target], doc.pages[self.page_index]
                self.page_index = target
            self.change(swap)
            GLib.idle_add(self.scroll_to_page)

    def insert_pages(self):
        doc = self.current
        if not (doc and doc.is_pdf):
            return self.say("Pages can be inserted into a PDF. Export a picture as PDF first.")

        def chosen(paths):
            added = []
            for path in paths:
                try:
                    added += document.load_pages(path)
                except (GLib.Error, OSError) as error:
                    self.say(str(error))
            if added:
                self.change(lambda: doc.pages.__setitem__(slice(self.page_index + 1, self.page_index + 1), added))

        self.choose_files(chosen)

    def on_markup(self, toggle):
        self.markup.set_visible(toggle.get_active())
        if not toggle.get_active():
            self.tool_buttons["select"].set_active(True)

    def on_tool(self, toggle, name):
        if toggle.get_active():
            self.tool = name

    def start_crop(self):
        self.markup_button.set_active(True)
        self.tool_buttons["crop"].set_active(True)

    def colour(self):
        rgba = self.colour_button.get_rgba()
        return (rgba.red, rgba.green, rgba.blue)

    def line_width(self, page):
        base = (1.2, 2.5, 5)[self.weight.get_selected()]
        return base if page.pdf else base * max(1, max(page.size) / 800)

    def ask_text(self, sheet, x, y, point):
        entry = Gtk.Entry(placeholder_text="Text", width_chars=24)
        popover = Gtk.Popover(child=entry)
        popover.set_parent(sheet)
        area = Gdk.Rectangle()
        area.x, area.y, area.width, area.height = int(x), int(y), 1, 1
        popover.set_pointing_to(area)

        def done(_entry):
            text = entry.get_text().strip()
            mark = {"kind": "text", "color": self.colour(), "width": self.line_width(sheet.page),
                    "points": [point], "text": text}
            popover.popdown()
            if text:
                self.change(lambda: sheet.page.marks.append(mark), rebuild=False)

        entry.connect("activate", done)
        popover.connect("closed", lambda p: GLib.idle_add(p.unparent))
        GLib.idle_add(lambda: popover.popup() or entry.grab_focus() and False)

    def adjust_size(self):
        doc = self.current
        if not doc or doc.is_pdf:
            return self.say("Adjust Size works on pictures.")
        width, height = doc.pages[0].size
        wide = Gtk.SpinButton.new_with_range(1, 30000, 1)
        high = Gtk.SpinButton.new_with_range(1, 30000, 1)
        lock = Gtk.CheckButton(label="Scale proportionally", active=True)
        wide.set_value(width)
        high.set_value(height)
        busy = []

        def follow(changed, other, ratio):
            if lock.get_active() and not busy:
                busy.append(True)
                other.set_value(max(1, round(changed.get_value() * ratio)))
                busy.pop()

        wide.connect("value-changed", follow, high, height / width)
        high.connect("value-changed", follow, wide, width / height)
        grid = Gtk.Grid(row_spacing=8, column_spacing=12, halign=Gtk.Align.CENTER)
        for row, (title, spin) in enumerate((("Width", wide), ("Height", high))):
            grid.attach(Gtk.Label(label=title, xalign=1), 0, row, 1, 1)
            grid.attach(spin, 1, row, 1, 1)
        grid.attach(lock, 1, 2, 1, 1)
        dialog = Adw.AlertDialog(heading="Image Dimensions", extra_child=grid)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", "OK")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)

        def answered(_d, response):
            if response == "ok":
                doc.resize(int(wide.get_value()), int(high.get_value()))
                self.after_change()

        dialog.connect("response", answered)
        dialog.present(self)

    def inspect(self):
        doc = self.current
        if not doc:
            return
        page = doc.pages[self.page_index]
        rows = [("Name", doc.name), ("Where", os.path.dirname(doc.path)),
                ("Kind", Gio.content_type_get_description(document.content_type(doc.path)))]
        try:
            info = os.stat(doc.path)
            rows += [("Size", GLib.format_size(info.st_size)),
                     ("Modified", time.strftime("%d %b %Y, %H:%M", time.localtime(info.st_mtime)))]
        except OSError:
            pass
        width, height = page.view_size()
        rows.append(("Page size", "%.0f × %.0f mm" % (width * 25.4 / 72, height * 25.4 / 72)) if doc.is_pdf
                    else ("Dimensions", "%.0f × %.0f pixels" % (width, height)))
        if doc.is_pdf:
            rows.append(("Pages", str(len(doc.pages))))
        grid = Gtk.Grid(row_spacing=6, column_spacing=12)
        for row, (title, value) in enumerate(rows):
            name = Gtk.Label(label=title, xalign=1, yalign=0)
            name.add_css_class("dim-label")
            grid.attach(name, 0, row, 1, 1)
            grid.attach(Gtk.Label(label=value, xalign=0, wrap=True, max_width_chars=32, selectable=True), 1, row, 1, 1)
        dialog = Adw.AlertDialog(heading="Inspector", extra_child=grid)
        dialog.add_response("close", "Close")
        dialog.present(self)

    # ------------------------------------------------------------ text
    def selected_rects(self, page):
        if not self.selection or self.selection[0] is not page:
            return []
        first, last = sorted(self.selection[1:])
        return page.lines(first, last)

    def copy(self):
        clipboard = self.get_clipboard()
        if self.selection:
            page, first, last = self.selection[0], *sorted(self.selection[1:])
            clipboard.set(page.text()[0][first:last + 1])
        elif self.current and not self.current.is_pdf:
            clipboard.set(Gdk.Texture.new_for_pixbuf(self.current.pages[0].pixbuf))

    def find(self, query):
        self.matches, self.match_list, self.match_at = {}, [], -1
        if self.current:
            for index, page in enumerate(self.current.pages):
                found = page.find(query) if len(query) > 1 else []
                if found:
                    self.matches[page] = found
                    self.match_list += [(index, rect) for rect in found]
        self.redraw()

    def next_match(self, by):
        if not self.match_list:
            return
        self.match_at = (self.match_at + by) % len(self.match_list)
        index, rect = self.match_list[self.match_at]
        sheet = self.sheets[index]
        found, place = sheet.compute_bounds(self.canvas_box)
        if found:
            _x, y = sheet.page.matrix(sheet.scale).transform_point(rect[0], rect[1])
            self.canvas.get_vadjustment().set_value(place.get_y() + y - 80)

    # ------------------------------------------------------------ keys and pointer
    def on_key(self, _controller, key, _code, state):
        if state & Gdk.ModifierType.CONTROL_MASK or isinstance(self.get_focus(), (Gtk.Text, Gtk.SpinButton)):
            return False
        if key in (Gdk.KEY_Right, Gdk.KEY_Left) or (self.current and not self.current.is_pdf
                                                    and key in (Gdk.KEY_Up, Gdk.KEY_Down)):
            self.step(1 if key in (Gdk.KEY_Right, Gdk.KEY_Down) else -1)
        elif key in (Gdk.KEY_space, Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            adjustment = self.canvas.get_vadjustment()
            back = key == Gdk.KEY_Page_Up or bool(state & Gdk.ModifierType.SHIFT_MASK)
            if adjustment.get_upper() > adjustment.get_page_size() + 1:
                adjustment.set_value(adjustment.get_value() + adjustment.get_page_size() * (-0.9 if back else 0.9))
            else:
                self.step(-1 if back else 1)
        elif key == Gdk.KEY_Delete:
            self.delete_page()
        elif key == Gdk.KEY_Escape:
            self.selection, self.pending = None, None
            self.tool_buttons["select"].set_active(True)
            self.redraw()
        else:
            return False
        return True

    def on_wheel(self, controller, _dx, dy):
        if controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK and self.current:
            self.set_zoom(self.scale_now() * (0.9 if dy > 0 else 1.1))
            return True
        return False

    # ------------------------------------------------------------ opening, saving, printing
    def say(self, text):
        self.toast.add_toast(Adw.Toast(title=text, timeout=4))

    def choose_files(self, then):
        kinds = Gtk.FileFilter(name="Pictures and PDFs")
        kinds.add_mime_type("application/pdf")
        kinds.add_mime_type("image/*")
        dialog = Gtk.FileDialog(title="Open", default_filter=kinds)

        def done(dialog, result):
            try:
                files = dialog.open_multiple_finish(result)
            except GLib.Error:
                return
            then([files.get_item(i).get_path() for i in range(files.get_n_items())])

        dialog.open_multiple(self, None, done)

    def open_dialog(self):
        self.choose_files(lambda paths: [self.add_file(p) for p in paths])

    def write(self, doc, target=None):
        try:
            doc.save(target)
        except Exception as error:  # the file stays as it was; say why
            self.say("Not saved: %s" % getattr(error, "message", error))
            return False
        if doc is self.current and not target:
            self.after_change()
        return True

    def save(self):
        doc = self.current
        if not doc or not doc.changed:
            return
        if os.path.splitext(doc.path)[1].lower() in (".pdf", *document.PICTURE_SAVERS):
            self.write(doc)
        else:
            self.export()

    def export(self):
        doc = self.current
        if not doc:
            return
        stem = os.path.splitext(doc.name)[0]
        dialog = Gtk.FileDialog(title="Export as PDF, PNG or JPEG (type the ending)",
                                initial_name=stem + (".pdf" if doc.is_pdf else ".png"),
                                initial_folder=Gio.File.new_for_path(os.path.dirname(doc.path)))

        def done(dialog, result):
            try:
                target = dialog.save_finish(result).get_path()
            except GLib.Error:
                return
            if self.write(doc, target):
                self.say("Exported %s" % os.path.basename(target))

        dialog.save(self, None, done)

    def print(self):
        doc = self.current
        if not doc:
            return
        job = Gtk.PrintOperation(n_pages=len(doc.pages), job_name=doc.name, embed_page_setup=True)

        def draw(_job, context, number):
            cr, page = context.get_cairo_context(), doc.pages[number]
            width, height = page.view_size()
            scale = min(context.get_width() / width, context.get_height() / height)
            cr.translate((context.get_width() - width * scale) / 2, (context.get_height() - height * scale) / 2)
            page.draw(cr, scale, printing=True)

        job.connect("draw-page", draw)
        job.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)

    def on_close(self, *_args):
        unsaved = [doc for doc in self.documents if doc.changed]
        if not unsaved:
            return False
        names = ", ".join(doc.name for doc in unsaved)
        dialog = Adw.AlertDialog(heading="Save the changes to %s?" % names,
                                 body="Your changes are lost if you don't save them.")
        for key, title in (("discard", "Don't Save"), ("cancel", "Cancel"), ("save", "Save")):
            dialog.add_response(key, title)
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)

        def answered(_d, response):
            if response == "cancel":
                return
            if response == "save" and not all(self.write(doc) for doc in unsaved):
                return
            for doc in unsaved:
                doc.changed = False
            self.close()

        dialog.connect("response", answered)
        dialog.present(self)
        return True


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP, flags=Gio.ApplicationFlags.HANDLES_OPEN)

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_open(self, files, _count, _hint):
        ours, others = [], []
        for file in files:
            path = file.get_path()
            (ours if path and document.can_open(path) else others).append(file)
        if ours:
            Window(self, [f.get_path() for f in ours]).present()
        for file in others:
            try:
                quick_look(file.get_uri())
            except GLib.Error as error:
                print("Preview could not open the file: %s" % error.message, file=sys.stderr)

    def do_activate(self):
        if self.get_active_window():
            return self.get_active_window().present()
        window = Window(self, [])
        window.present()
        window.open_dialog()


if __name__ == "__main__":
    GLib.set_prgname(APP)
    sys.exit(App().run(sys.argv))
