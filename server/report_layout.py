"""Светлая тема GeoSystem для печати. Размеры заданы в пунктах от верха листа A4."""

import re
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from .catalog import ASSETS

W, H = A4
LEFT = 28
WIDTH = W - 2 * LEFT
RIGHT = W - LEFT
BOTTOM = 791
GAP = 10
HALF = (WIDTH - GAP) / 2

# Значения светлой темы из web/theme.css. Системная тема браузера на PDF не влияет.
PAGE, WHITE, INK, GRAY = "#f1f3f7", "#ffffff", "#192136", "#566379"
EDGE, MUTED, SELECTED = "#dfe4ec", "#f3f5f9", "#eaf1ff"
BLUE, ACTION, BAR = "#2155cc", "#245be0", "#4477ec"
AMBER, AMBER_BG, PARTIAL = "#914a06", "#fff3de", "#e58927"
RED, RED_BG, GREEN = "#a42e31", "#fff0f1", "#087861"
REGULAR, BOLD = "GeoInter", "GeoInterBold"
for name, weight in [(REGULAR, "Regular"), (BOLD, "SemiBold")]:
    pdfmetrics.registerFont(TTFont(name, str(ASSETS / f"Inter-{weight}.ttf")))
pdfmetrics.registerFontFamily(REGULAR, normal=REGULAR, bold=BOLD)

METRIC = re.compile(
    r"(?:Vs30|Mw\s*≥)\s*\d+(?:[.,]\d+)?(?: м/с)?|\d+(?:[.,]\d+)? (?:%|м/с|км)(?![а-я])"
)


def date(value):
    return ".".join(value[:10].split("-")[::-1]) if value else "—"


def paragraph(value, width, size=9.7, color=INK, bold=False, metrics=False):
    # Вся разметка добавляется после экранирования полей пользователя.
    msg = escape(str(value))
    if metrics:
        msg = METRIC.sub(lambda m: "<b>" + m[0].replace(" ", "&#160;") + "</b>", msg)
    style = ParagraphStyle(
        "Geo",
        fontName=BOLD if bold else REGULAR,
        fontSize=size,
        leading=size * 1.38,
        textColor=HexColor(color),
        spaceShrinkage=0,
        splitLongWords=True,
    )
    para = Paragraph(msg, style)
    para.wrap(width, H)
    return para


class Paper:
    def __init__(self, r, tabs):
        self.buf = BytesIO()
        self.c = Canvas(
            self.buf, pagesize=A4, pageCompression=1, initialFontName=REGULAR
        )
        self.c.setTitle("GeoSystem · " + r["project"]["name"])
        self.c.setAuthor("GeoSystem")
        self.r = r
        self.tabs = tabs
        self.done = set()
        self.has_summary = False

    def finish(self):
        self.c.save()
        return self.buf.getvalue()

    def box(self, x, y, w, h, fill=WHITE, radius=0, stroke=None):
        c = self.c
        c.setFillColor(HexColor(fill))
        if stroke:
            c.setStrokeColor(HexColor(stroke))
            c.setLineWidth(0.7)
        c.roundRect(
            x,
            H - y - h,
            w,
            h,
            min(radius, h / 2, w / 2),
            fill=1,
            stroke=int(bool(stroke)),
        )

    def card(self, y, h, x=LEFT, w=WIDTH):
        self.box(x, y, w, h, WHITE, 7, EDGE)

    def line(self, x, y, x2, y2, color=EDGE, weight=0.65):
        self.c.setStrokeColor(HexColor(color))
        self.c.setLineWidth(weight)
        self.c.line(x, H - y, x2, H - y2)

    def label(self, x, y, value, size=9.5, color=INK, bold=False, align="left"):
        c = self.c
        c.setFillColor(HexColor(color))
        c.setFont(BOLD if bold else REGULAR, size)
        draw = {
            "left": c.drawString,
            "right": c.drawRightString,
            "center": c.drawCentredString,
        }
        draw[align](x, H - y, str(value))

    def put(self, p, x, y):
        p.drawOn(self.c, x, H - y - p.height)
        return y + p.height

    def write(self, x, y, value, width=WIDTH - 32, *args, **kwargs):
        return self.put(paragraph(value, width, *args, **kwargs), x, y)

    def anchor(self, key, title):
        if key not in self.done:
            self.c.bookmarkPage(key)
            self.c.addOutlineEntry(title, key)
            self.done.add(key)

    def page(self, key, title, sub=None):
        c = self.c
        if self.done:
            c.showPage()
        self.anchor(key, title)
        self.box(0, 0, W, H, PAGE)
        self.box(0, 0, W, 44)
        self.line(0, 44, W, 44)
        # Три слоя из логотипа в web/index.html.
        c.saveState()
        c.setLineJoin(1)
        c.setLineCap(1)
        for path in [
            [(2, 12), (18, 3), (34, 12), (18, 21), (2, 12)],
            [(2, 18), (18, 27), (34, 18)],
            [(2, 24), (18, 33), (34, 24)],
        ]:
            for (a, b), (d, e) in zip(path, path[1:]):
                self.line(
                    LEFT + a * 0.56,
                    12 + b * 0.56,
                    LEFT + d * 0.56,
                    12 + e * 0.56,
                    ACTION,
                    1.45,
                )
        c.restoreState()
        self.label(LEFT + 25, 26.7, "GeoSystem", 13.5, INK, True)
        # Подчёркнут текущий раздел. В PDF вкладки ведут к первой странице раздела.
        sizes = [pdfmetrics.stringWidth(t, BOLD, 8.7) for t in self.tabs.values()]
        spacing = min(17, (WIDTH - 119 - sum(sizes)) / max(1, len(sizes) - 1))
        x = RIGHT - sum(sizes) - spacing * (len(sizes) - 1)
        for (section, name), w in zip(self.tabs.items(), sizes):
            self.label(x, 25.5, name, 8.7, BLUE if key == section else GRAY, True)
            if section == key:
                self.box(x - 3, 42, w + 6, 2, ACTION)
            c.linkRect(
                "", section, (x - 3, H - 44, x + w + 3, H), relative=0, thickness=0
            )
            x += w + spacing
        self.label(LEFT, 78, title, 18.2, INK, True)
        self.label(
            RIGHT,
            77,
            self.r.get("header") or "Оценка на " + date(self.r["project"].get("as_of")),
            8.8,
            GRAY,
            False,
            "right",
        )
        self.line(LEFT, 805, RIGHT, 805)
        self.label(
            LEFT, 822, "Учебный прототип   /   " + self.r["id"][:12].upper(), 8, GRAY
        )
        self.label(
            W / 2,
            822,
            "Расчёт от " + date(self.r["created"]) + " UTC",
            8,
            GRAY,
            False,
            "center",
        )
        self.label(RIGHT, 822, f"Стр. {c.getPageNumber():02}", 8.5, BLUE, True, "right")
        return self.write(LEFT, 88, sub, WIDTH, 9.5, GRAY) + 12 if sub else 93

    def section(self, y, title, detail=None, x=LEFT, w=WIDTH):
        self.label(x + 15, y + 23, title, 11.6, INK, True)
        if detail:
            self.label(x + w - 15, y + 22.5, detail, 8.4, GRAY, False, "right")

    def note(self, y, title, body, fill=WHITE, color=BLUE):
        p = paragraph(body, WIDTH - 32, 9.4)
        h = p.height + 46
        self.box(LEFT, y, WIDTH, h, fill, 7, EDGE if fill == WHITE else None)
        self.label(LEFT + 16, y + 21, title, 10.7, color, True)
        self.put(p, LEFT + 16, y + 29)
        return y + h + GAP

    def metrics(self, y, items):
        w = (WIDTH - (len(items) - 1) * GAP) / len(items)
        for i, (name, v) in enumerate(items):
            x = LEFT + i * (w + GAP)
            self.card(y, 62, x, w)
            self.label(x + 12, y + 19, name, 8.5, GRAY)
            size = min(16.5, (w - 24) / pdfmetrics.stringWidth(v, BOLD, 1))
            self.label(x + 12, y + 46, v, size, BLUE if not i else INK, True)
        return y + 62 + GAP

    def table(self, y, columns, rows, rh=26, highlight=None):
        # Координаты колонок указывают на левый или правый край текста.
        for i, row in enumerate([[col[1] for col in columns], *rows]):
            top = y + i * rh
            if not i or i - 1 == highlight:
                self.box(
                    LEFT + 12, top, WIDTH - 24, rh, MUTED if not i else SELECTED, 4
                )
            elif i > 1 and i - 2 != highlight:
                self.line(LEFT + 15, top, RIGHT - 15, top)
            for j, ((pos, _, align), val) in enumerate(zip(columns, row)):
                self.label(
                    LEFT + pos,
                    top + rh / 2 + 3,
                    val,
                    8.6 if not i else 9.6,
                    GRAY if not i else BLUE if i - 1 == highlight else INK,
                    not i or i - 1 == highlight or not j,
                    align,
                )
        return y + (len(rows) + 1) * rh
