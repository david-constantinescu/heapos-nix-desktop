"""What Preview has open: pages of PDFs and pictures, the marks on them, and how they are written back. No window code."""
import copy
import io
import math
import os
import tempfile

import cairo
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Poppler", "0.18")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Poppler  # noqa: E402

PICTURE_SAVERS = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".tif": "tiff", ".tiff": "tiff", ".bmp": "bmp"}


def content_type(path):
    kind, _uncertain = Gio.content_type_guess(path, None)
    return kind or ""


def can_open(path):
    kind = content_type(path)
    return kind == "application/pdf" or (kind.startswith("image/") and not os.path.isdir(path))


class Page:
    """One sheet: a PDF page or a picture, turned and cropped as asked, with marks in its own coordinates."""

    def __init__(self, path, pdf=None, index=0, pixbuf=None, source=None):
        self.path, self.pdf, self.index, self.pixbuf, self.source = path, pdf, index, pixbuf, source
        self.rotation = 0
        self.crop = None  # (x, y, width, height) before turning
        self.marks = []
        self._text = None

    @property
    def size(self):
        if self.pdf:
            return self.pdf.get_page(self.index).get_size()
        return self.pixbuf.get_width(), self.pixbuf.get_height()

    @property
    def box(self):
        return self.crop or (0, 0, *self.size)

    def view_size(self):
        _x, _y, w, h = self.box
        return (h, w) if self.rotation % 180 else (w, h)

    def matrix(self, scale):
        """Page coordinates to coordinates on screen."""
        x, y, w, h = self.box
        m = cairo.Matrix()
        m.scale(scale, scale)
        if self.rotation == 90:
            m.translate(h, 0)
        elif self.rotation == 180:
            m.translate(w, h)
        elif self.rotation == 270:
            m.translate(0, w)
        m.rotate(math.radians(self.rotation))
        m.translate(-x, -y)
        return m

    def to_page(self, scale, x, y):
        back = self.matrix(scale)
        back.invert()
        return back.transform_point(x, y)

    def draw_content(self, cr, printing=False):
        width, height = self.size
        if self.pdf:
            cr.set_source_rgb(1, 1, 1)
            cr.rectangle(0, 0, width, height)
            cr.fill()
            page = self.pdf.get_page(self.index)
            (page.render_for_printing if printing else page.render)(cr)
        else:
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
            cr.rectangle(0, 0, width, height)
            cr.fill()

    def draw(self, cr, scale, printing=False):
        cr.save()
        cr.transform(self.matrix(scale))
        cr.rectangle(*self.box)
        cr.clip()
        self.draw_content(cr, printing)
        for mark in self.marks:
            draw_mark(cr, mark)
        cr.restore()

    # text of a PDF page: letters and the rectangle of each, both in page coordinates
    def text(self):
        if self._text is None:
            self._text = ("", [])
            if self.pdf:
                page = self.pdf.get_page(self.index)
                found, rects = page.get_text_layout()
                if found:
                    self._text = (page.get_text(), [(r.x1, r.y1, r.x2 - r.x1, r.y2 - r.y1) for r in rects])
        return self._text

    def letter_at(self, x, y):
        _text, rects = self.text()
        best, far = None, 40 ** 2
        for i, (rx, ry, rw, rh) in enumerate(rects):
            dx = max(rx - x, 0, x - rx - rw)
            dy = max(ry - y, 0, y - ry - rh) * 4  # the right line matters more than the right column
            if dx * dx + dy * dy < far:
                best, far = i, dx * dx + dy * dy
        return best

    def lines(self, first, last):
        """The rectangles that cover letters first..last, one for each line."""
        out = []
        for rx, ry, rw, rh in self.text()[1][first:last + 1]:
            if rw <= 0 or rh <= 0:
                continue
            if out and abs(out[-1][1] - ry) < rh / 2:
                ox, oy, ow, oh = out[-1]
                left, right = min(ox, rx), max(ox + ow, rx + rw)
                out[-1] = (left, min(oy, ry), right - left, max(oh, rh))
            else:
                out.append((rx, ry, rw, rh))
        return out

    def find(self, query):
        if not (self.pdf and query):
            return []
        height = self.size[1]
        return [(r.x1, height - r.y2, r.x2 - r.x1, r.y2 - r.y1)
                for r in self.pdf.get_page(self.index).find_text(query)]


def bounds(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def draw_mark(cr, mark):
    """mark: {"kind", "color": (r, g, b), "width", "points": [...], "rects": [...], "text"}"""
    cr.save()
    red, green, blue = mark["color"]
    cr.set_source_rgb(red, green, blue)
    cr.set_line_width(mark["width"])
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    kind, points = mark["kind"], mark.get("points") or []
    if kind == "highlight":
        cr.set_operator(cairo.OPERATOR_MULTIPLY)
        cr.set_source_rgb(1, 0.91, 0.35)
        for rect in mark["rects"]:
            cr.rectangle(*rect)
        cr.fill()
    elif kind == "draw" and points:
        cr.move_to(*points[0])
        for point in points[1:] or points:
            cr.line_to(*point)
        cr.stroke()
    elif kind in ("rectangle", "oval"):
        x, y, w, h = bounds(points)
        if w and h:
            if kind == "rectangle":
                cr.rectangle(x, y, w, h)
            else:
                cr.save()
                cr.translate(x + w / 2, y + h / 2)
                cr.scale(w / 2, h / 2)
                cr.arc(0, 0, 1, 0, 2 * math.pi)
                cr.restore()
            cr.stroke()
    elif kind in ("line", "arrow"):
        (x1, y1), (x2, y2) = points[0], points[-1]
        cr.move_to(x1, y1)
        cr.line_to(x2, y2)
        if kind == "arrow":
            angle, head = math.atan2(y2 - y1, x2 - x1), mark["width"] * 4
            for side in (-1, 1):
                cr.move_to(x2, y2)
                cr.line_to(x2 - head * math.cos(angle + side * 0.45), y2 - head * math.sin(angle + side * 0.45))
        cr.stroke()
    elif kind == "text":
        cr.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        size = mark["width"] * 6
        cr.set_font_size(size)
        x, y = points[0]
        for row, line in enumerate(mark["text"].split("\n")):
            cr.move_to(x, y + row * size * 1.25)
            cr.show_text(line)
    cr.restore()


class Document:
    """One file in the window: a picture (one page) or a PDF (its pages, which can be moved, removed and added to)."""

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.is_pdf = content_type(self.path) == "application/pdf"
        self.pages = load_pages(self.path)
        self.changed = False
        self.history = []

    @property
    def name(self):
        return os.path.basename(self.path)

    def remember(self):
        """Call before a change, so it can be undone."""
        state = []
        for page in self.pages:
            state.append((page, page.rotation, page.crop, copy.deepcopy(page.marks), page.pixbuf))
        self.history.append((state, self.changed))
        del self.history[:-100]
        self.changed = True

    def undo(self):
        if not self.history:
            return False
        state, self.changed = self.history.pop()
        self.pages = []
        for page, rotation, crop, marks, pixbuf in state:
            page.rotation, page.crop, page.marks, page.pixbuf = rotation, crop, marks, pixbuf
            self.pages.append(page)
        return True

    def resize(self, width, height):
        page = self.pages[0]
        self.remember()
        sx, sy = width / page.pixbuf.get_width(), height / page.pixbuf.get_height()
        page.pixbuf = page.pixbuf.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)
        page.crop = page.crop and (page.crop[0] * sx, page.crop[1] * sy, page.crop[2] * sx, page.crop[3] * sy)
        for mark in page.marks:
            mark["points"] = [(x * sx, y * sy) for x, y in mark.get("points") or []]
            mark["rects"] = [(x * sx, y * sy, w * sx, h * sy) for x, y, w, h in mark.get("rects") or []]
            mark["width"] *= (sx + sy) / 2

    def save(self, target=None):
        """Writes the file beside its target first, so a failure never leaves half a file."""
        target = os.path.abspath(target or self.path)
        ending = os.path.splitext(target)[1].lower()
        if ending != ".pdf" and ending not in PICTURE_SAVERS:
            raise ValueError("This kind of picture cannot be written. Export it as PNG, JPEG or PDF.")
        handle, scratch = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".preview-", suffix=ending)
        os.close(handle)
        try:
            if ending == ".pdf":
                write_pdf(self.pages, scratch)
            else:
                write_picture(self.pages[0], scratch, PICTURE_SAVERS[ending])
            mode = os.stat(target).st_mode & 0o777 if os.path.exists(target) else 0o644
            os.chmod(scratch, mode)
            os.replace(scratch, target)
        finally:
            if os.path.exists(scratch):
                os.unlink(scratch)
        if target == self.path:
            self.changed, self.history = False, []
            self.pages = load_pages(target)  # the marks are part of the file now


def load_pages(path):
    if content_type(path) == "application/pdf":
        with open(path, "rb") as handle:
            data = handle.read()  # read whole: the file may be written over later
        pdf = Poppler.Document.new_from_bytes(GLib.Bytes.new(data), None)
        return [Page(path, pdf=pdf, index=i, source=data) for i in range(pdf.get_n_pages())]
    pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
    return [Page(path, pixbuf=pixbuf.apply_embedded_orientation() or pixbuf)]


def write_picture(page, path, kind):
    width, height = (max(1, round(v)) for v in page.view_size())
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    cr = cairo.Context(surface)
    if kind == "jpeg":
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
    page.draw(cr, 1, printing=True)
    pixbuf = Gdk.pixbuf_get_from_surface(surface, 0, 0, width, height)
    keys, values = (["quality"], ["92"]) if kind == "jpeg" else ([], [])
    pixbuf.savev(path, kind, keys, values)


def _drawn(width, height, draw):
    """A one-page PDF of what draw(cr) paints."""
    data = io.BytesIO()
    surface = cairo.PDFSurface(data, width, height)
    draw(cairo.Context(surface))
    surface.finish()
    data.seek(0)
    return data


def write_pdf(pages, path):
    """PDF pages keep their text: marks are laid over them. Pictures become pages."""
    from pypdf import PdfReader, PdfWriter, Transformation
    from pypdf.generic import RectangleObject

    writer, readers = PdfWriter(), {}
    for page in pages:
        if page.pdf:
            reader = readers.get(id(page.pdf))
            if reader is None:
                reader = readers[id(page.pdf)] = PdfReader(io.BytesIO(page.source))
            out = writer.add_page(reader.pages[page.index])
            out.transfer_rotation_to_content()  # page coordinates now match what was on screen
            left, bottom = float(out.cropbox.left), float(out.cropbox.bottom)
            width, height = page.size
            if page.marks:
                def marks(cr, page=page):
                    for mark in page.marks:
                        draw_mark(cr, mark)
                overlay = PdfReader(_drawn(width, height, marks)).pages[0]
                out.merge_transformed_page(overlay, Transformation().translate(left, bottom))
            if page.crop:
                x, y, w, h = page.crop
                out.cropbox = RectangleObject((left + x, bottom + height - y - h, left + x + w, bottom + height - y))
            if page.rotation:
                out.rotate(page.rotation)
        else:
            width, height = page.view_size()
            data = _drawn(width * 0.75, height * 0.75, lambda cr, page=page: page.draw(cr, 0.75, printing=True))
            writer.add_page(PdfReader(data).pages[0])
    with open(path, "wb") as handle:
        writer.write(handle)
