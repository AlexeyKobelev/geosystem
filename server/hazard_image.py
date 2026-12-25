"""Один автономный PNG для карточки результата и печатного отчёта."""

from bisect import bisect_right
from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
from shapely import Polygon, box

from .basemap import print_map, visible_names
from .catalog import ASSETS
from .hazard import ACCENT, HEIGHT, INK, TOP, TOTAL, WIDTH, geography, project, rate

ZOOM = 2


@lru_cache(maxsize=24)
def face(size, bold=False):
    return ImageFont.truetype(
        str(ASSETS / ("Inter-SemiBold.ttf" if bold else "Inter-Regular.ttf")),
        size * ZOOM,
    )


def render(data, site):
    z = ZOOM
    image = Image.new("RGB", (WIDTH * z, TOTAL * z), "white")
    d = ImageDraw.Draw(image)

    def xy(x, y):
        return round(x * z), round(y * z)

    def line(points, color, weight=1):
        d.line(
            [xy(*p) for p in points],
            fill=color,
            width=max(1, round(z * weight)),
            joint="curve",
        )

    def rect(x, y, w, h, fill, r=0):
        d.rounded_rectangle([xy(x, y), xy(x + w, y + h)], radius=r * z, fill=fill)

    def text(x, y, s, size=20, color=INK, bold=False, anchor="lm", halo=0):
        d.text(
            xy(x, y),
            s,
            font=face(size, bold),
            fill=color,
            anchor=anchor,
            stroke_width=round(halo * z),
            stroke_fill="white",
        )

    scale = data["scale"]
    cx, cy = data["center"]
    sx, sy = data["site_xy"]
    base = TOP + HEIGHT

    def color(p):
        return (
            data["missing_color"]
            if p is None
            else data["colors"][
                min(len(data["colors"]) - 1, bisect_right(data["bins"], p) - 1)
            ]
        )

    rect(0, TOP, WIDTH, HEIGHT, "#edf1f4")
    for cell in data["cells"]:
        d.polygon(
            [xy(*p) for p in cell["points"]],
            fill=color(cell["probability"]),
            outline="white",
            width=z,
        )
    # Подложка и ячейки строятся в одной проекции. Отдельно рисуем контуры и подписи.
    clip = (0, TOP * z, WIDTH * z, base * z)
    background = print_map(site, data).resize(
        (WIDTH * z, HEIGHT * z), Image.Resampling.BICUBIC
    )
    image.paste(Image.blend(background, image.crop(clip), 0.42), clip)
    # Контуры суши и стран. Не соединяем разорванные линии на антимеридиане.
    lines = geography()
    x, y = project(lines[:, :, 0], lines[:, :, 1], site)
    x = WIDTH / 2 + (x - cx) * scale
    y = TOP + HEIGHT / 2 - (y - cy) * scale
    visible = (
        (x.max(axis=1) >= 0)
        & (x.min(axis=1) <= WIDTH)
        & (y.max(axis=1) >= TOP)
        & (y.min(axis=1) <= base)
    )
    for xs, ys in zip(x[visible], y[visible]):
        if abs(xs[1] - xs[0]) < WIDTH * 0.6:
            line(zip(xs, ys), "#415566", 1.15)
    # Белая подложка сохраняет различимость контура на всех цветах.
    for ring in data["outlines"]:
        for weight, c in [(8, "#ffffff"), (4, INK)]:
            line([*ring, ring[0]], c, weight)
    # Значения подписываются только при достаточном размере ячейки.
    borders = [Polygon(r).boundary for r in data["outlines"]]
    occupied = [
        box(sx - 21, sy - 21, sx + 21, sy + 21),
        box(0, base - 94, 245, base),
        box(WIDTH - 115, TOP, WIDTH, TOP + 145),
    ]
    for name, u, v in visible_names(site, data):
        label_width = face(18, True).getlength(name) / z
        for direction in (1, -1):
            offset = 29 if abs(u - sx) < 26 and abs(v - sy) < 26 else 9
            a = u + direction * offset
            left = a if direction == 1 else a - label_width
            rect_name = box(left - 6, v - 17, left + label_width + 6, v + 17)
            if (
                left < 8
                or left + label_width > WIDTH - 8
                or any(b.intersects(rect_name) for b in occupied)
            ):
                continue
            if abs(u - sx) >= 21 or abs(v - sy) >= 21:
                d.ellipse(
                    [xy(u - 4, v - 4), xy(u + 4, v + 4)],
                    fill=INK,
                    outline="white",
                    width=z,
                )
            text(left, v, name, 18, INK, True, halo=2)
            occupied.append(rect_name)
            break
        if len(occupied) >= 14:
            break
    if scale > 1.02:
        for cell in data["cells"]:
            poly = Polygon(cell["points"])
            a, b = poly.centroid.coords[0]
            p = cell["probability"]
            if p is None or min(a, WIDTH - a) < 43 or min(b - TOP, base - b) < 22:
                continue
            if (a < 245 and b > base - 94) or (a > WIDTH - 115 and b < TOP + 145):
                continue
            if poly.area < 7100:
                continue
            digits = 2 if cell["id"] == data["cell_id"] or p < 0.01 else 1
            label = rate(p, digits).replace(" ", "")
            size = 17 if scale < 1.6 else 20
            half = face(size, True).getlength(label) / (2 * z) + 3
            for dx, dy in [
                (0, 0),
                (0, -27),
                (0, 27),
                (-36, 0),
                (36, 0),
                (0, -43),
                (0, 43),
            ]:
                u, v = a + dx, b + dy
                if abs(u - sx) < half + 21 and abs(v - sy) < 38:
                    continue
                if min(u, WIDTH - u) < half or min(v - TOP, base - v) < 19:
                    continue
                bounds = box(u - half, v - 15, u + half, v + 15)
                if (
                    poly.covers(bounds)
                    and not any(q.intersects(bounds) for q in occupied)
                    and not any(linework.intersects(bounds) for linework in borders)
                ):
                    text(u, v, label, size, INK, True, "mm", 1.8)
                    break
    # Контрастный маркер площадки.
    for rad, c in [(18, "white"), (14, INK), (5, "white")]:
        d.ellipse([xy(sx - rad, sy - rad), xy(sx + rad, sy + rad)], fill=c)
    # Масштабная линейка и север.
    bar = max(
        v
        for v in [1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000, 2000]
        if v * scale <= 186
    )
    length = scale * bar
    rect(20, base - 79, length + 34, 62, "#ffffff", 8)
    text(37 + length / 2, base - 57, str(bar) + " км", 17, INK, True, "mm")
    line(
        [
            (37, base - 42),
            (37, base - 33),
            (37 + length, base - 33),
            (37 + length, base - 42),
        ],
        INK,
        3,
    )
    rect(WIDTH - 84, TOP + 19, 64, 100, "white", 10)
    text(WIDTH - 52, TOP + 42, "С", 22, INK, True, "mm")
    d.polygon(
        [
            xy(WIDTH - 52, TOP + 57),
            xy(WIDTH - 36, TOP + 104),
            xy(WIDTH - 52, TOP + 94),
            xy(WIDTH - 68, TOP + 104),
        ],
        fill=INK,
    )
    rect(0, 0, WIDTH, TOP, "white")
    rect(0, base, WIDTH, TOTAL - base, "white")
    text(1, 32, f"Вероятность события Mw ≥ 6   /   {site['year']} год", 30, INK, True)
    text(WIDTH - 1, 20, "GeoSystem  ·  H3 r3", 21, ACCENT, True, "rm")
    coords = f"{site['latitude']:.4f}°   /   {site['longitude']:.4f}°".replace(".", ",")
    text(WIDTH - 1, 48, coords, 18, INK, False, "rm")
    count = len(data["colors"]) + 1
    step = WIDTH / count
    labels = [
        "< 0,1 %",
        "0,1–1 %",
        "1–5 %",
        "5–10 %",
        "10–20 %",
        "20–40 %",
        "≥ 40 %",
        "Нет оценки",
    ]
    for i, c in enumerate([*data["colors"], data["missing_color"]]):
        rect(i * step + 3, base + 21, step - 6, 25, c, 4)
        text(i * step + step / 2, base + 69, labels[i], 19, INK, True, "mm")
    for rad, c in [(10, INK), (3, "white")]:
        d.ellipse(
            [xy(15 - rad, base + 121 - rad), xy(15 + rad, base + 121 + rad)], fill=c
        )
    text(35, base + 121, "Площадка", 20)
    line([(205, base + 121), (252, base + 121)], INK, 4)
    text(265, base + 121, "Граница района", 20)
    line([(505, base + 121), (553, base + 121)], "#516673", 1.5)
    text(565, base + 121, "Берега и границы стран", 19)
    text(WIDTH - 2, base + 121, "Основа · Natural Earth", 17, "#526e7f", False, "rm")
    out = BytesIO()
    image.resize((1800, 1482), Image.Resampling.LANCZOS).save(out, format="PNG")
    return out.getvalue()
