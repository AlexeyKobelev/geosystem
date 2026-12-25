"""Графики PNG и вёрстка аналитического отчёта. Все числа берутся из сохранённой оценки."""

import math
from io import BytesIO
from threading import RLock

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader

from .hazard import rate
from .report_layout import (
    AMBER,
    AMBER_BG,
    BAR,
    BLUE,
    BOTTOM,
    EDGE,
    GAP,
    GRAY,
    GREEN,
    HALF,
    INK,
    LEFT,
    MUTED,
    PARTIAL,
    RED,
    RED_BG,
    RIGHT,
    SELECTED,
    WHITE,
    WIDTH,
    H,
    Paper,
    date,
    paragraph,
)

LOCK = RLock()
TYPES = dict(
    mine="Подземная шахта",
    residential="Жилое здание",
    hospital="Больница",
    school="Школа",
    industrial="Промышленный объект",
    other="Другое сооружение",
)
STAGES = dict(
    planning="Сроки не определены",
    before_start="До начала работ",
    before_handover="До начала сдачи",
    handover_or_later="Срок сдачи наступил",
)
PRI = dict(priority="Приоритет", review="Проверка", lower_priority="Обычный")


def num(v, n=2):
    if v is None:
        return "—"
    return f"{v:,.{n}f}".replace(",", " ").replace(".", ",")


def png(chart, compact=False):
    with LOCK:
        data = chart["data"][0]
        labels, values = data["x"], data["y"]
        layout = chart["layout"]
        fig = Figure(figsize=(7, 3.8) if compact else (10.4, 4.4), dpi=150)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#d9e6ea", linewidth=0.75)
        bars = ax.bar(
            range(len(labels)), values, color=data["marker"]["color"], width=0.61
        )
        size = 12 if compact else 11
        ax.set_title(
            layout["title"]["text"],
            loc="left",
            size=size + 2,
            color=INK,
            fontweight="bold",
            pad=18,
        )
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=7, labelcolor=GRAY, labelsize=size - 1)
        ax.set_xticks(
            range(len(labels)), labels, rotation=55 if len(labels) > 10 else 0
        )
        ax.set_ylabel(layout["yaxis"]["title"]["text"], size=size - 1, color=GRAY)
        ax.set_xlabel(
            layout["xaxis"]["title"]["text"], size=size - 1, color=GRAY, labelpad=9
        )
        percent = layout["yaxis"]["title"]["text"].endswith("%")
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=not percent))
        ax.set_ylim(0, max(values) * 1.23 if max(values) else 1)
        if len(labels) < 13:
            ax.bar_label(
                bars,
                labels=[
                    (num(v, 2) if v >= 0.01 else "<0,01") if percent and v else str(v)
                    for v in values
                ],
                padding=4,
                color=INK,
                fontsize=size,
            )
        fig.tight_layout(pad=1)
        out = BytesIO()
        fig.savefig(out, format="png")
        return out.getvalue()


def pdf(result, hazard_png=None):
    with LOCK:
        return _pdf(result, hazard_png)


def _pdf(r, hazard_png):
    d = r["decision"]
    a = d.get("advice") if d.get("verdict") else None
    tabs = {}
    if a:
        tabs["site"] = "Оценка"
        if a.get("design"):
            tabs["design"] = "Проект"
    if (r.get("impact") or {}).get("events"):
        tabs["impact"] = "Сотрясения"
    if r.get("hazard_map") and hazard_png:
        tabs["map"] = "Карта"
    tabs["history"] = "История"
    if r.get("forecast"):
        tabs["forecast"] = "Прогноз"
    if r.get("tectonics"):
        tabs["plates"] = "Тектоника"
    if r.get("soil"):
        tabs["soil"] = "Грунты"

    doc = Paper(r, tabs)
    p = r["project"]
    region = (
        f"контур из {len(p['polygon'])} вершин"
        if p.get("polygon")
        else f"радиус {num(p['radius_km'], 1)} км"
    )
    coords = f"{num(p['latitude'], 4)}° широты   ·   {num(p['longitude'], 4)}° долготы"
    if a:
        end = overview(doc, a, region, coords)
        if "design" in tabs:
            design(doc, a, end)
    if "impact" in tabs:
        impact_page(doc, coords)
    if "map" in tabs:
        hazard_page(doc, hazard_png, region)
    history_page(doc, region, coords)
    if "forecast" in tabs:
        forecast_page(doc)
    if "plates" in tabs:
        tectonics_page(doc, region)
    if "soil" in tabs:
        soil_page(doc, coords)
    return doc.finish()


def overview(doc, a, region, coords):
    r = doc.r
    p = r["project"]
    caption = "Оценка площадки" if a.get("site") else "Архивное заключение по проекту"
    y = doc.page("site", caption)
    y = (
        doc.write(
            LEFT,
            y,
            p["name"] + "   /   " + TYPES[p["building_type"]],
            WIDTH,
            11.5,
            BLUE,
            True,
        )
        + 4
    )
    doc.label(LEFT, y + 9, coords + "   ·   " + region, 9.1, GRAY)
    doc.label(RIGHT, y + 9, a["stage"], 9.1, GRAY, True, "right")
    y += 23
    if p.get("start_date"):
        status = STAGES.get(r["decision"]["facts"].get("project_stage"), "")
        y = (
            doc.write(
                LEFT,
                y,
                f"Работы с {date(p['start_date'])}   ·   Начало сдачи {date(p.get('handover_date'))}   ·   {status}",
                WIDTH,
                9,
                GRAY,
            )
            + 8
        )
    color, tint = {
        "complex": (RED, RED_BG),
        "stop": (RED, RED_BG),
        "candidate": (GREEN, "#e8f8f3"),
        "documented": (GREEN, "#e8f8f3"),
        "insufficient": (GRAY, WHITE),
    }.get(a["verdict"], (AMBER, AMBER_BG))
    title = paragraph(a["recommendation"], WIDTH - 36, 14, color, True)
    body = paragraph(
        " ".join(
            filter(
                None,
                [a["now"], a["position"], (a.get("restriction") or {}).get("detail")],
            )
        ),
        WIDTH - 36,
        10,
    )
    height = title.height + body.height + 34
    doc.box(LEFT, y, WIDTH, height, tint, 7, EDGE if tint == WHITE else None)
    doc.box(LEFT, y + 9, 3, height - 18, color, 1.5)
    top = doc.put(title, LEFT + 18, y + 13)
    doc.put(body, LEFT + 18, top + 6)
    y += height + GAP
    if (a.get("site") or {}).get("profile"):
        profile = a["site"]["profile"]
        w = WIDTH / len(profile)
        labels = [paragraph(row["label"], w - 26, 8.8, GRAY) for row in profile]
        vals = [
            paragraph(row["value"], w - 26, 10.1, INK, True, True) for row in profile
        ]
        offset = max(l.height for l in labels) + 18
        h = offset + max(v.height for v in vals) + 13
        doc.card(y, h)
        for i, (lab, val) in enumerate(zip(labels, vals)):
            x = LEFT + w * i
            if i:
                doc.line(x, y + 12, x, y + h - 12)
            doc.put(lab, x + 13, y + 12)
            doc.put(val, x + 13, y + offset)
        y += h + GAP

    # Измеряем каждый пункт, чтобы заголовок следующего блока не остался внизу страницы.
    compact = len(a.get("design", [])) == 1
    gap = 6 if compact else 9
    for key, heading, accent in [
        ("limitations", "Что нужно уточнить", PARTIAL),
        ("warnings", "Что может повлиять на проект", BAR),
    ]:
        bullets = [
            paragraph(rec["text"], WIDTH - 46, 9.6, metrics=True) for rec in a[key]
        ]
        while bullets:
            if y + 50 + bullets[0].height > BOTTOM:
                y = doc.page("site", caption, p["name"])
            h = 37 if compact else 41
            part = []
            while bullets and y + h + bullets[0].height + gap <= BOTTOM:
                point = bullets.pop(0)
                part.append(point)
                h += point.height + gap
            if not part:
                raise ValueError("Пункт заключения превышает рабочую высоту листа A4")
            doc.card(y, h)
            doc.section(y, heading)
            row = y + (30 if compact else 34)
            for point in part:
                doc.box(LEFT + 16, row + 5, 4.5, 4.5, accent, 2.25)
                row = doc.put(point, LEFT + 30, row) + gap
            y += h + GAP
    if a.get("zoning_note"):
        note = paragraph(a["zoning_note"], WIDTH, 9.2, GRAY)
        if y + note.height > BOTTOM:
            y = doc.page("site", "Районирование", p["name"])
        y = doc.put(note, LEFT, y) + 8
    if compact:
        return y - 6
    if y + 127 <= BOTTOM:
        doc.label(LEFT, y + 18, "События по фильтрам карты", 11.6, INK, True)
        doc.label(
            RIGHT,
            y + 18,
            f"{p['start_year']}–{p['end_year']} гг.   ·   Mw ≥ {num(p['min_mw'], 2)}",
            8.7,
            GRAY,
            False,
            "right",
        )
        y = summary_metrics(doc, y + 30)
        y = doc.write(LEFT, y, r["warning"], WIDTH, 8.9, GRAY) + 7
        doc.has_summary = True
    if not a.get("design"):
        closing(doc, y, a, "site")
    return y


def closing(doc, y, a, key):
    body = paragraph(a["checkpoint"], WIDTH - 32, 9.4)
    scope = paragraph(a["scope"], WIDTH - 2, 8.9, GRAY)
    if y + body.height + scope.height + 56 > BOTTOM:
        y = doc.page(key, "Повторная оценка", doc.r["project"]["name"])
    y = doc.note(y, "Когда повторить оценку", a["checkpoint"])
    doc.put(scope, LEFT + 1, y)


def design_tile(item, w, size):
    desc = item.get("recommendation") or " ".join(
        part for part in (item.get("action"), item.get("reason")) if part
    )
    parts = []
    if item.get("owner"):
        parts.append(paragraph(item["owner"], w - 28, 8.6, BLUE, True))
    parts.append(paragraph(item["title"], w - 28, size + 1.7, BLUE, True))
    parts.append(paragraph(desc, w - 28, size, metrics=True))
    output = (
        paragraph(item["result"], w - 46, size - 0.5) if item.get("result") else None
    )
    h = sum(p.height for p in parts) + 6 * (len(parts) - 1) + 27
    return parts, output, h, output.height + 31 if output else 0


def design_row(items, size):
    w = HALF if len(items) > 1 else WIDTH
    tiles = [design_tile(t, w, size) for t in items]
    output_h = max(t[3] for t in tiles)
    height = max(t[2] for t in tiles) + (output_h + 10 if output_h else 0)
    return tiles, w, output_h, height


def draw_row(doc, y, row):
    tiles, w, output_h, height = row
    for j, (parts, output, _, _) in enumerate(tiles):
        x = LEFT + (w + GAP) * j
        doc.card(y, height, x, w)
        top = y + 13
        for block in parts:
            top = doc.put(block, x + 14, top) + 6
        if output:
            start = y + height - 13 - output_h
            doc.box(x + 13, start, w - 26, output_h, MUTED, 5)
            doc.label(x + 23, start + 14, "Результат", 8.4, BLUE, True)
            doc.put(output, x + 23, start + 20)
    return y + height + GAP


def design(doc, a, end):
    p = doc.r["project"]
    title = "Что предусмотреть в проекте"
    sub = p["name"] + "   /   " + TYPES[p["building_type"]]
    items = a["design"]
    closing_h = (
        paragraph(a["checkpoint"], WIDTH - 32, 9.4).height
        + paragraph(a["scope"], WIDTH - 2, 8.9).height
        + 56
    )
    # Короткое задание помещается под оценкой на первой странице.
    if len(items) == 1:
        row = design_row(items, 9.3)
        if end + 34 + row[-1] + closing_h <= BOTTOM:
            doc.anchor("design", title)
            doc.label(LEFT, end + 15, title, 12.5, INK, True)
            closing(doc, draw_row(doc, end + 24, row), a, "design")
            return

    # Для шахты группируем по три карточки на листе. На последнем листе
    # резервируем место для контрольного срока вместе с последней рекомендацией.
    groups = (
        [items]
        if len(items) <= 4
        else [items[i : i + 3] for i in range(0, len(items), 3)]
    )
    for pos, group in enumerate(groups):
        last = pos == len(groups) - 1
        subtitle = sub
        if len(groups) > 1:
            start = pos * 3 + 1
            subtitle = f"{sub}   ·   Рекомендации {start}–{start + len(group) - 1} из {len(items)}"
        y = doc.page("design", title, subtitle)
        step = 1 if len(group) <= 2 else 2
        for size in (10.7, 10.2, 9.9, 9.6, 9.3):
            rows = [
                design_row(group[i : i + step], size)
                for i in range(0, len(group), step)
            ]
            if (
                y + sum(row[-1] + GAP for row in rows) + (closing_h if last else 0)
                <= BOTTOM
            ):
                break
        for index, row in enumerate(rows):
            reserve = closing_h if last and index == len(rows) - 1 else 0
            if y + row[-1] + GAP + reserve > BOTTOM and index:
                y = doc.page("design", title, sub)
            y = draw_row(doc, y, row)
    closing(doc, y, a, "design")


def hazard_page(doc, png_data, region):
    r = doc.r
    layer = r["hazard_map"]
    v = (r.get("forecast") or {}).get("values", {})
    y = doc.page(
        "map",
        "Карта сейсмической опасности",
        f"Район наблюдений  ·  {region}     /     Сетка H3, уровень {layer.get('resolution', 3)}",
    )
    im = ImageReader(BytesIO(png_data))
    iw, ih = im.getSize()
    w = min(WIDTH - 24, 430 * iw / ih)
    h = w * ih / iw
    doc.card(y, h + 18)
    doc.c.drawImage(im, LEFT + (WIDTH - w) / 2, H - y - 9 - h, width=w, height=h)
    y = doc.metrics(
        y + h + 18 + GAP,
        [
            ("В ячейке площадки", rate(v.get("p_m6"))),
            (
                "Диапазон в районе",
                rate(layer["minimum"]) + " – " + rate(layer["maximum"]),
            ),
            ("Ячеек с оценкой", f"{layer['valid']} из {layer['intersecting']}"),
        ],
    )
    y = doc.note(
        y,
        "Как читать карту",
        "Цвет показывает вероятность хотя бы одного события за год в целой ячейке. В диапазон входят ячейки, которые пересекают район и прошли проверку полноты каталога. Складывать их вероятности нельзя. "
        f"Серым показаны ячейки без подтверждённой полноты для Mw ≥ 6. В выбранном районе их {layer['missing']}. Соседние ячейки за контуром приведены для сравнения.",
    )
    doc.write(
        LEFT,
        y,
        "Карта не определяет интенсивность сотрясений на участке или ожидаемый ущерб объекту.",
        WIDTH,
        9,
        GRAY,
    )


def annual(doc, y, data):
    # Число подписей ограничиваем шириной, но рисуем каждый год, включая нулевые.
    xs, ys = data["x"], data["y"]
    n = len(xs)
    if not n:
        return doc.note(y, "События по годам", "Нет данных за выбранный период.")
    peak = max(ys) or 1
    power = 10 ** max(0, math.floor(math.log10(peak / 4)))
    step = math.ceil(peak / (power * 4)) * power
    doc.card(y, 161)
    partial = any(str(l).endswith("*") for l in xs)
    doc.section(y, "События по годам", "* Неполный год" if partial else "Число событий")
    if partial:
        doc.box(RIGHT - 99, y + 16, 7, 7, PARTIAL, 1.5)
    start = LEFT + 53
    span = WIDTH - 71
    bottom = y + 132
    for i in range(5):
        t = bottom - i * 22
        doc.label(start - 9, t + 3, num(i * step, 0), 8, GRAY, False, "right")
        doc.line(start, t, start + span, t, EDGE, 0.6)
    cell = span / n
    width = min(46, cell * 0.57)
    for i, (year, count) in enumerate(zip(xs, ys)):
        x = start + (i + 0.5) * cell
        h = count * 22 / step
        if h:
            doc.box(
                x - width / 2,
                bottom - h,
                width,
                h,
                PARTIAL if str(year).endswith("*") else BAR,
                1.8,
            )
        if n <= 14:
            doc.label(x, bottom - h - 6, num(count, 0), 8.4, INK, True, "center")
        gap = math.ceil(n / 14)
        if i == n - 1 or (i % gap == 0 and i + gap < n):
            doc.label(x, bottom + 16, year, 8.2, GRAY, False, "center")
    return y + 161 + GAP


def distribution(doc, x, y, title, data):
    xs, ys = data["x"], data["y"]
    doc.card(y, 194, x, HALF)
    doc.section(y, title, "События", x, HALF)
    scale = max(ys, default=0) or 1
    step = 151 / max(1, len(xs))
    for i, (label, count) in enumerate(zip(xs, ys)):
        top = y + 33 + step * (i + 0.5)
        doc.label(x + 15, top + 3, str(label).replace(".", ","), 8.5, GRAY)
        doc.box(x + 67, top - 4, HALF - 127, 8, MUTED, 2)
        if count:
            doc.box(x + 67, top - 4, (HALF - 127) * count / scale, 8, BAR, 2)
        doc.label(x + HALF - 15, top + 3, num(count, 0), 9, INK, True, "right")


def summary_metrics(doc, y):
    s = doc.r["stats"]
    return doc.metrics(
        y,
        [
            ("Всего событий", num(s["count"], 0)),
            ("Макс. магнитуда Mw", num(s["maximum"], 3).rstrip("0").rstrip(",")),
            ("С магнитудой от 6", num(s["m6_count"], 0)),
            ("Ср. глубина, км", num(s["mean_depth"])),
        ],
    )


def history_page(doc, region, coords):
    r = doc.r
    p, s = r["project"], r["stats"]
    title = "История землетрясений"
    filters = f"{p['start_year']}–{p['end_year']} гг.   ·   {region}   ·   Mw ≥ {num(p['min_mw'], 2)}"
    y = doc.page("history", title, filters)
    if "site" not in doc.tabs:
        y = (
            doc.write(
                LEFT,
                y,
                p["name"] + "   /   " + TYPES[p["building_type"]] + "   /   " + coords,
                WIDTH,
                9.4,
                BLUE,
                True,
            )
            + 10
        )
        y = doc.note(
            y,
            "Архивная оценка",
            "Повторите расчёт, чтобы получить актуальные рекомендации для проекта. "
            + r["warning"],
            AMBER_BG,
            AMBER,
        )
    if not doc.has_summary:
        y = summary_metrics(doc, y)
    charts = r["charts"]
    y = annual(doc, y, charts["annual"]["data"][0])
    for i, (key, caption) in enumerate(
        [("magnitude", "Магнитуда Mw"), ("depth", "Глубина, км")]
    ):
        distribution(doc, LEFT + (HALF + GAP) * i, y, caption, charts[key]["data"][0])
    y += 201
    y = (
        doc.write(
            LEFT,
            y,
            f"Интервалы включают левую границу, последний замкнут. Исключено записей без Mw — {s['unknown_mw']}, без корректной глубины в графике глубин — {s.get('excluded_depths', 0)}.",
            WIDTH,
            8.2,
            GRAY,
        )
        + 7
    )
    events = (r.get("strongest") or [])[:5]
    if events:
        h = 44 + (len(events) + 1) * 20
        if y + h + (90 if "forecast" not in doc.tabs else 40) > BOTTOM:
            y = doc.page("history", title, filters)
        doc.card(y, h)
        doc.section(y, "Самые сильные землетрясения", "Расстояние до эпицентра")
        doc.table(
            y + 34,
            [
                (21, "Год", "left"),
                (133, "Магнитуда Mw", "right"),
                (230, "Глубина, км", "right"),
                (330, "До участка, км", "right"),
                (515, "Широта и долгота", "right"),
            ],
            [
                [
                    e["year"],
                    num(e["magnitude"]),
                    num(e["depth"], 1),
                    num(e["distance_km"], 1),
                    num(e["latitude"]) + "°,  " + num(e["longitude"]) + "°",
                ]
                for e in events
            ],
            rh=20,
        )
        y += h + 8
    elif "site" in doc.tabs:
        y = doc.note(
            y,
            "События в районе",
            "По заданным фильтрам записей нет. Сверьте период и границы района.",
        )
    latest = (s["latest_global_event"] or "—")[:19].replace("T", " ")
    source = paragraph(
        f"GEM до 2024 г. и USGS с 2025 г.  ·  Ревизия {s['revision']}  ·  Последнее событие в общей базе USGS — {latest} UTC. Полнота каталогов может различаться.",
        WIDTH,
        8.2,
        GRAY,
    )
    if y + source.height > BOTTOM:
        y = doc.page("history", title, filters)
    y = doc.put(source, LEFT, y) + 10
    if "forecast" in doc.tabs and y + 42 <= BOTTOM:
        doc.write(
            LEFT,
            y,
            "Магнитуда характеризует событие. Для оценки сотрясений на участке нужны сведения об источнике, расстоянии и местных грунтах. История охватывает выбранный район, а прогноз относится к целой ячейке с площадкой.",
            WIDTH,
            8.9,
            GRAY,
        )
    if "forecast" not in doc.tabs:
        reason = r.get("limitation") or "Годовая оценка недоступна."
        message = f"Прогноз на {p['year']} год недоступен. " + reason
        doc.write(LEFT, y, message, WIDTH, 9, AMBER, True)


def forecast_page(doc):
    r = doc.r
    v = r["forecast"]["values"]
    y = doc.page(
        "forecast",
        "Прогноз сейсмических событий",
        f"{r['project']['year']} год   ·   Ячейка H3 {v.get('cell_id', '')}   ·   Вероятность хотя бы одного события за год",
    )
    doc.card(y, 209)
    doc.section(y, "Вероятность по порогам магнитуды", "Доля от 100 %")
    rows = []
    for i, (key, threshold) in enumerate(
        zip(["m45", "m50", "m52", "m6", "m7"], ["4,5", "5,0", "5,2", "6,0", "7,0"])
    ):
        flag = key == "m45" or v["mc_status_" + key] != "estimated_below_threshold"
        label = "Mw ≥ " + threshold + (" *" if flag else "")
        top = y + 49 + i * 32
        value = v["p_" + key]
        doc.label(LEFT + 16, top + 3.3, label, 9.8, INK, True)
        doc.box(LEFT + 97, top - 6, WIDTH - 200, 12, MUTED, 3)
        if value:
            doc.box(LEFT + 97, top - 6, (WIDTH - 200) * value, 12, BAR, 3)
        doc.label(RIGHT - 16, top + 3.5, rate(value, 3), 10.2, BLUE, True, "right")
        interval = (
            num(v[key + "_lo90"]) + " – " + num(v[key + "_hi90"])
            if key + "_lo90" in v
            else "—"
        )
        rows.append(
            [label, PRI[v["priority_" + key]], num(v.get(key + "_q50")), interval]
        )
    y += 219
    doc.card(y, 219)
    doc.section(y, "Максимальная магнитуда при достижении порога", "За год в ячейке")
    doc.table(
        y + 36,
        [
            (21, "Порог", "left"),
            (136, "Приоритет анализа", "left"),
            (345, "Медиана Mw", "right"),
            (515, "Интервал 90 %", "right"),
        ],
        rows,
        28,
        3,
    )
    y += 229
    y = doc.note(
        y,
        "Как читать прогноз",
        "Если за год произойдёт событие с магнитудой не ниже порога, медиана и интервал описывают максимальную магнитуду за этот год. Для Mw ≥ 7 рассчитана только вероятность. Радиус наблюдений меняет количество событий в истории, границы ячейки остаются прежними.",
    )
    y = doc.note(
        y,
        "Границы применимости",
        "* Порог 4,5 экспериментальный. Звёздочкой также отмечены пороги, для которых полнота регистрации не подтверждена. По прогнозу нельзя определить дату толчка, интенсивность сотрясений на площадке или вероятность повреждения объекта.",
    )
    doc.write(LEFT, y, r["warning"], WIDTH, 8.9, GRAY)


def district(doc, p, y, region):
    doc.card(y, 188, LEFT, 182)
    doc.section(y, "Схема района", "С ↑", LEFT, 182)
    cx, cy = LEFT + 91, H - y - 94
    c = doc.c
    c.saveState()
    c.setFillColor(HexColor(SELECTED))
    c.setStrokeColor(HexColor(BLUE))
    c.setLineWidth(1.4)
    if p.get("polygon"):
        points = [
            (
                ((lon - p["longitude"] + 180) % 360 - 180)
                * math.cos(math.radians(p["latitude"])),
                lat - p["latitude"],
            )
            for lon, lat in p["polygon"]
        ]
        xx, yy = zip(*points)
        mx, my = (min(xx) + max(xx)) / 2, (min(yy) + max(yy)) / 2
        factor = min(
            146 / max(1e-10, max(xx) - min(xx)), 105 / max(1e-10, max(yy) - min(yy))
        )
        path = c.beginPath()
        for i, (dx, dy) in enumerate(points):
            (path.moveTo if i == 0 else path.lineTo)(
                cx + (dx - mx) * factor, cy + (dy - my) * factor
            )
        path.close()
        c.drawPath(path, stroke=1, fill=1)
        cx -= mx * factor
        cy -= my * factor
    else:
        c.circle(cx, cy, 50, fill=1, stroke=1)
    c.setFillColor(HexColor(BLUE))
    c.setStrokeColor(HexColor(WHITE))
    c.circle(cx, cy, 6, fill=1, stroke=1)
    c.restoreState()
    doc.label(LEFT + 91, y + 171, region.capitalize(), 9, GRAY, True, "center")


def vector_tile(doc, x, y, name, v, empty):
    doc.card(y, 172, x, HALF)
    doc.section(y, name, x=x, w=HALF)
    if not v:
        doc.write(x + 15, y + 43, empty, HALF - 30, 9.7, GRAY)
        return
    doc.label(x + 15, y + 56, num(v["speed_mm_year"]) + " мм/год", 16, BLUE, True)
    doc.label(
        x + 15,
        y + 79,
        "Азимут   "
        + (num(v["azimuth_deg"]) + "°" if v["azimuth_deg"] is not None else "—"),
        9.4,
        INK,
        True,
    )
    for index, (label, key) in enumerate(
        [("Восток", "east_mm_year"), ("Север", "north_mm_year")]
    ):
        doc.label(x + 15, y + 103 + index * 16, label, 9.2, GRAY)
        doc.label(
            x + 135,
            y + 103 + index * 16,
            num(v[key]) + " мм/год",
            9.2,
            INK,
            False,
            "right",
        )
    doc.write(x + 15, y + 136, v.get("cell_id") or v["reference"], HALF - 30, 8.5, GRAY)
    if v["azimuth_deg"] is not None:
        c = doc.c
        c.saveState()
        ox = x + 207
        oy = H - y - 87
        doc.label(ox, y + 49, "С", 8.3, GRAY, True, "center")
        c.setStrokeColor(HexColor(EDGE))
        c.setFillColor(HexColor(MUTED))
        c.setLineWidth(1)
        c.circle(ox, oy, 30, stroke=1, fill=1)
        c.translate(ox, oy)
        c.setStrokeColor(HexColor(BLUE))
        c.setLineCap(1)
        c.setLineWidth(2.1)
        c.rotate(-v["azimuth_deg"])
        c.line(0, -16, 0, 20)
        c.line(0, 20, -5, 12)
        c.line(0, 20, 5, 12)
        c.restoreState()


def tectonics_page(doc, region):
    p, t = doc.r["project"], doc.r["tectonics"]
    b = t["boundary"]
    motion = t["itrf"]
    plates = (
        ", ".join(a["name"] + " (" + a["code"] + ")" for a in t["plates"])
        or "Нет однозначной привязки"
    )
    y = doc.page("plates", "Тектоника площадки", p.get("address") or p["name"])
    district(doc, p, y, region)
    x, w = LEFT + 192, WIDTH - 192
    doc.card(y, 188, x, w)
    doc.section(y, "Ближайшая граница", "PB2002", x, w)
    top = doc.write(
        x + 15, y + 35, "Плита площадки — " + plates + ".", w - 30, 9.3, GRAY
    )
    top = doc.write(
        x + 15,
        top + 4,
        f"{b['pair']}   ·   {b['label']}   ·   {num(b['distance_km'], 1)} км",
        w - 30,
        10.2,
        INK,
        True,
    )
    doc.label(
        x + 15, top + 27, num(b["relative_mm_year"], 1) + " мм/год", 17, BLUE, True
    )
    doc.write(
        x + 15,
        top + 37,
        "Относительная скорость двух плит на ближайшем участке границы. Расстояние отсчитано от маркера. Нормальная составляющая "
        + num(b["divergence_mm_year"], 1)
        + " мм/год. Отрицательное значение означает сближение.",
        w - 30,
        9.25,
        GRAY,
    )
    y += 188
    doc.label(LEFT, y + 32, "Движение в горизонтальной плоскости", 13.3, INK, True)
    y += 45
    vector_tile(
        doc,
        LEFT,
        y,
        "GSRM   /   ячейка H3",
        t["gsrm"],
        "В ячейке нет подходящего узла GSRM.",
    )
    reason = (
        "Внешний запрос для этой оценки отключён."
        if t["itrf_status"] == "disabled"
        else "Нет ответа от EarthScope. Движение точки не рассчитано."
    )
    if not motion and t["gsrm"] and {"latitude", "longitude"} <= t["gsrm"].keys():
        # У отключённого внешнего расчёта нет скорости. Рядом показываем реальную
        # привязку GSRM, а состояние ITRF2020 выводим отдельной строкой.
        g = t["gsrm"]
        x = LEFT + HALF + GAP
        doc.card(y, 172, x, HALF)
        doc.section(y, "Привязка GSRM", x=x, w=HALF)
        doc.write(x + 15, y + 40, "Центр ячейки H3", HALF - 30, 8.9, GRAY)
        doc.label(
            x + 15,
            y + 72,
            f"{num(g['latitude'], 4)}°  ·  {num(g['longitude'], 4)}°",
            11.3,
            INK,
            True,
        )
        if g.get("node_distance_km") is not None:
            doc.label(
                x + 15,
                y + 93,
                "До узла сетки   " + num(g["node_distance_km"], 1) + " км",
                9.2,
                GRAY,
            )
        doc.line(x + 15, y + 106, x + HALF - 15, y + 106)
        doc.write(x + 15, y + 116, "ITRF2020   /   точка", HALF - 30, 9.4, BLUE, True)
        doc.write(x + 15, y + 133, reason, HALF - 30, 8.8, GRAY)
    else:
        vector_tile(doc, LEFT + HALF + GAP, y, "ITRF2020   /   точка", motion, reason)
    y += 172 + GAP
    y = doc.note(
        y,
        "Как читать скорости",
        "GSRM описывает движение земной коры в регионе. EarthScope рассчитывает движение жёсткой плиты в системе ITRF2020 NNR по координатам площадки. Стрелки показывают азимут по часовой стрелке от севера. Границы плит в разных источниках могут различаться. Эти скорости нельзя складывать или трактовать как измеренный сдвиг основания объекта.",
    )
    if motion:
        prefix = (
            "Архивный ответ EarthScope"
            if t["itrf_status"] == "stale"
            else "Ответ EarthScope"
        )
        y = (
            doc.write(
                LEFT,
                y,
                prefix + " от " + date(motion["retrieved"]) + " UTC.",
                WIDTH,
                9,
                BLUE,
                True,
            )
            + 6
        )
    doc.write(
        LEFT,
        y,
        "PB2002 · Bird (2003), H. Ahlenius, Nordpil / ODC-By. GSRM · пакет GeoSystem v4. Адресный поиск · Photon / © OpenStreetMap contributors.",
        WIDTH,
        8.6,
        GRAY,
    )


def soil_grid(doc, y, us):
    node = us["data"]
    x = LEFT + 209
    doc.card(y, 190, x, WIDTH - 209)
    doc.section(y, "USGS ShakeMap", x=x, w=WIDTH - 209)
    doc.write(x + 15, y + 36, us["label"], 175 if node else WIDTH - 239, 8.6, GRAY)
    if not node:
        doc.write(
            x + 15,
            y + 76,
            "Сеточная скорость не определена. Проверьте наличие измерений на строительной площадке.",
            WIDTH - 239,
            9.7,
            GRAY,
        )
        return
    doc.write(
        x + 15,
        y + 63,
        f"{num(node['vs30'], 0)} м/с  ·  узел в {num(node['offset_km'])} км",
        175,
        9.5,
        BLUE,
        True,
    )
    doc.write(
        x + 15, y + 85, f"{node['event_id']}   /   v{node['version']}", 175, 8.8, GRAY
    )
    doc.label(
        x + 15,
        y + 110,
        f"Шаг {num(node['dx_km'])} × {num(node['dy_km'])} км",
        8.8,
        GRAY,
    )
    doc.label(x + 15, y + 129, "Север вверху. В центре — узел.", 8.5, GRAY)
    scales = ["#be4c36", "#f0ac43", "#338980", "#d1dce3"]
    for i, row in enumerate(node["window"]):
        for j, vv in enumerate(row):
            tint = scales[3 if vv is None else 0 if vv < 180 else 1 if vv < 360 else 2]
            doc.box(RIGHT - 131 + j * 10.5, y + 20 + i * 10.5, 9.6, 9.6, tint, 1)
    doc.box(RIGHT - 78.5, y + 72.5, 9.6, 9.6, INK, 1)
    doc.box(RIGHT - 76.7, y + 74.3, 6, 6, WHITE)
    doc.line(x + 15, y + 148, RIGHT - 15, y + 148)
    for offset, label, tint in zip(
        [15, 74, 153, 234], ["< 180", "180 – < 360", "≥ 360 м/с", "Нет оценки"], scales
    ):
        doc.box(x + offset, y + 163, 8, 8, tint, 1)
        doc.label(x + offset + 12, y + 170, label, 8.2, GRAY)


def soil_page(doc, coords):
    p, soil = doc.r["project"], doc.r["soil"]
    y = doc.page("soil", "Грунтовые условия площадки", coords)
    sg = soil["isric"]
    profile = sg["data"]
    doc.card(y, 190, LEFT, 199)
    doc.section(y, "Скорость волн Vs30", x=LEFT, w=199)
    value = num(soil["vs30"]) + " м/с" if soil["vs30"] is not None else "Нет данных"
    doc.label(LEFT + 15, y + 58, value, 18, BLUE, True)
    top = doc.write(LEFT + 15, y + 73, soil["basis_label"], 169, 9.6, INK, True)
    doc.write(
        LEFT + 15,
        top + 9,
        soil.get("survey_ref")
        or "Средняя по времени прохождения скорость поперечных волн в верхних 30 м.",
        169,
        8.5,
        GRAY,
    )
    soil_grid(doc, y, soil["usgs"])
    y += 200
    if profile:
        details = (
            "Сетка 10 км. До центра ячейки "
            + num(profile["offset_km"])
            + " км. Оценку для окрестностей нужно проверить на участке. "
            if profile.get("scope") == "regional"
            else ""
        )
        note = paragraph(
            details
            + "Плотность указана для сухой мелкозёмистой фракции. Прочерк означает пропуск.",
            WIDTH - 30,
            8.5,
            GRAY,
        )
        rows = profile["profile"]
        h = 86 + 27 * (len(rows) + 1) + note.height
        doc.card(y, h)
        doc.section(
            y, "Состав почвы по глубине", "ISRIC SoilGrids   /   " + sg["label"]
        )
        fields = [
            ("sand", "Песок", "#ce913b"),
            ("silt", "Пыль", "#4588ac"),
            ("clay", "Глина", "#8345a5"),
        ]
        for i, (_, name, color) in enumerate(fields):
            x = LEFT + 16 + i * 65
            doc.box(x, y + 38, 8, 8, color, 1.5)
            doc.label(x + 13, y + 45, name, 8.6, GRAY)
        top = doc.table(
            y + 57,
            [
                (20, "Слой, см", "left"),
                (134, "Песок, %", "right"),
                (200, "Пыль, %", "right"),
                (265, "Глина, %", "right"),
                (289, "Доли фракций", "left"),
                (518, "Плотность, г/см³", "right"),
            ],
            [
                [
                    row["depth_cm"].replace("-", "–"),
                    *[num(row[field], 1) for field, _, _ in fields],
                    "",
                    num(row["bdod"]),
                ]
                for row in rows
            ],
            27,
        )
        for i, row in enumerate(rows):
            start = LEFT + 289
            doc.box(start, y + 93 + 27 * i, 113, 9, MUTED)
            for field, _, color in fields:
                value = row[field]
                if value is not None:
                    doc.box(start, y + 93 + 27 * i, value * 1.13, 9, color)
                    start += value * 1.13
        doc.put(note, LEFT + 15, top + 12)
        y += h + GAP
        y = (
            doc.write(
                LEFT,
                y,
                profile["product"]
                + "   ·   "
                + date(profile["retrieved"])
                + " UTC   /   ISRIC — World Soil Information, CC BY 4.0",
                WIDTH,
                8.5,
                GRAY,
            )
            + 11
        )
    else:
        y = doc.note(
            y,
            "Состав почвы по глубине",
            "ISRIC SoilGrids. "
            + sg["label"]
            + ". Состав почвы в точке не получен. Не переносите значения соседних участков без проверки.",
        )
    y = doc.note(
        y,
        "Границы применимости",
        "Профиль до 2 м относится к поверхности. Для ствола и подземных выработок нужны разрез массива, ориентировка трещин и напряжённое состояние на глубине."
        if p["building_type"] == "mine"
        else "Доли частиц в верхних двух метрах почвы не определяют несущую способность. Для выбора основания нужны разрез, уровень воды и нагрузки.",
    )
    imp = doc.r.get("impact")
    if imp and not imp["events"]:
        doc.note(y, "Сотрясения на площадке", imp["message"], AMBER_BG, AMBER)


def impact_page(doc, coords):
    imp = doc.r["impact"]
    e = imp["events"][0]
    y = doc.page("impact", "Сотрясения на площадке", coords)
    source = "изыскания" if imp["basis"] == "survey" else "сетка USGS"
    y = doc.metrics(
        y,
        [
            ("Период", f"{imp['start_year']}–{imp['end_year']}"),
            ("Радиус", "200 км"),
            ("События в расчёте", str(imp["qualifying"])),
            ("Vs30 · " + source, num(imp["vs30"], 1) + " м/с"),
        ],
    )
    doc.card(y, 168)
    doc.section(y, "Повторение события с наибольшей PGA", imp["method"])
    values = e["values"]
    cols = [
        (21, "Показатель", "left"),
        (305, "Медиана", "right"),
        (515, "Разброс ±1σ", "right"),
    ]
    doc.table(
        y + 33,
        cols,
        [
            [
                title,
                num(values[k]["median"], 4) + " g",
                num(values[k]["low"], 4) + " – " + num(values[k]["high"], 4) + " g",
            ]
            for k, title in zip(
                ("pga", "sa02", "sa1"),
                (
                    "Пиковое ускорение PGA",
                    "Спектральное Sa (0,2 с)",
                    "Спектральное Sa (1,0 с)",
                ),
            )
        ],
        24,
        0,
    )
    doc.write(
        LEFT + 15,
        y + 138,
        "Ускорения в долях g, затухание 5 %. Разброс указан в логарифмической шкале.",
        WIDTH - 30,
        8.5,
        GRAY,
    )
    y += 178
    h = 78 + 24 * (len(imp["events"]) + 1)
    doc.card(y, h)
    doc.section(y, "События с наибольшей медианой PGA", "До трёх событий")
    cols = [
        (21, "Год", "left"),
        (93, "Mw", "right"),
        (176, "Глубина, км", "right"),
        (255, "Очаг, км", "right"),
        (288, "Эпицентр", "left"),
        (515, "PGA", "right"),
    ]
    doc.table(
        y + 31,
        cols,
        [
            [
                row["year"],
                num(row["mw"], 3),
                num(row["depth_km"], 1),
                num(row["distance_km"], 1),
                num(row["latitude"], 3) + "°, " + num(row["longitude"], 3) + "°",
                num(row["values"]["pga"]["median"], 4) + " g",
            ]
            for row in imp["events"]
        ],
        24,
        0,
    )
    doc.write(
        LEFT + 15,
        y + h - 36,
        f"Первая строка · {e['source']} · {num(e['epicentral_km'], 1)} км до эпицентра. Исключено по глубине и расстоянию — {imp['omitted']}, по магнитуде свыше 7,5 — {imp['large']}.",
        WIDTH - 30,
        8.4,
        GRAY,
    )
    y += h + GAP
    y = doc.note(y, "Что учесть в проекте", imp["message"])
    caption = imp["window"] + " " + imp["limits"]
    if imp.get("open_years"):
        caption += (
            " Неполные годы наблюдений — "
            + ", ".join(map(str, imp["open_years"]))
            + "."
        )
    doc.write(LEFT, y, caption, WIDTH, 8.8, GRAY)


def compare_pdf(data):
    from .catalog import stamp, utcnow

    with LOCK:
        rows = data["rows"]
        created = stamp(utcnow())
        meta = dict(
            id="СРАВНЕНИЕ",
            created=created,
            project={"name": "Сравнение площадок", "as_of": rows[0]["as_of"]},
            header="Разные даты оценки"
            if len({r["as_of"] for r in rows}) > 1
            else None,
        )
        doc = Paper(meta, {"summary": "Сравнение", "details": "Площадки"})
        y = doc.page(
            "summary",
            "Сравнение площадок",
            "Предварительный отбор для дальнейших изысканий   ·   "
            + str(len(rows))
            + " варианта"
            if len(rows) < 5
            else "Предварительный отбор для дальнейших изысканий   ·   5 вариантов",
        )
        winner = next(
            (i for i, r in enumerate(rows) if r["id"] == data["winner"]), None
        )
        y = doc.note(
            y,
            "Вывод для проектировщика",
            data["message"],
            SELECTED if winner is not None else AMBER_BG,
            BLUE if winner is not None else AMBER,
        )
        h = 52 + 29 * (len(rows) + 1)
        doc.card(y, h)
        doc.section(y, "Прогноз и сотрясения", "Ускорения в долях g")
        doc.table(
            y + 37,
            [
                (23, "№", "left"),
                (166, "Вероятность Mw ≥ 6", "right"),
                (273, "PGA", "right"),
                (393, "Sa (0,2 с)", "right"),
                (513, "Sa (1,0 с)", "right"),
            ],
            [
                [i + 1] + [r["formatted"][k] for k in data["criteria"]]
                for i, r in enumerate(rows)
            ],
            29,
            winner,
        )
        y += h + 10
        for i, r in enumerate(rows, 1):
            y = (
                doc.write(
                    LEFT + 1,
                    y,
                    f"{i}. "
                    + r["name"]
                    + "   ·   "
                    + num(r["latitude"], 5)
                    + "°, "
                    + num(r["longitude"], 5)
                    + "°",
                    WIDTH - 2,
                    9.3,
                    BLUE if winner == i - 1 else INK,
                    True,
                )
                + 5
            )
        y += 6
        if y > 475:
            y = doc.page("summary", "Сопоставление показателей")
        if data["reasons"]:
            y = doc.note(y, "Чем различаются варианты", " ".join(data["reasons"]))
        y = (
            doc.write(
                LEFT,
                y,
                "Сравниваем годовую вероятность события в ячейке и максимумы медиан PGA и Sa. Вариант предпочтителен, если по каждому критерию он не хуже каждого конкурента, хотя бы одно значение в каждой паре ниже, а дополнительных ограничений и пробелов нет.",
                WIDTH,
                9.1,
                GRAY,
            )
            + 7
        )
        doc.write(LEFT, y, data["note"], WIDTH, 9.1, GRAY)
        y = doc.page(
            "details",
            "Данные по площадкам",
            "Kanno et al. (2006)   ·   Сотрясения на поверхности   ·   Радиус 200 км",
        )
        for i, r in enumerate(rows, 1):
            dsc = f"{TYPES[r['kind']]}   ·   Оценка на {date(r['as_of'])}   ·   Прогноз на {r['year']} год   ·   {r['id'][:12].upper()}"
            text = paragraph(f"{i}. {r['name']}", WIDTH - 32, 11, BLUE, True)
            info = paragraph(
                (r["restriction"] or r["title"])
                + ". "
                + r["ground"]
                + ". "
                + r["action"],
                WIDTH - 32,
                9.4,
            )
            h = 73 + text.height + info.height
            if y + h > BOTTOM:
                y = doc.page("details", "Данные по площадкам")
            doc.card(y, h)
            top = doc.put(text, LEFT + 16, y + 11)
            doc.label(LEFT + 16, top + 14, dsc, 8.3, GRAY)
            top = doc.put(info, LEFT + 16, top + 21)
            doc.write(
                LEFT + 16,
                top + 6,
                f"{r['period']} гг. · Событий Mw ≥ 6 — {r['m6']}. В расчёте ускорений — {r['count']}. За границами метода — {r['large'] + r['missing']}, в том числе Mw > 7,5 — {r['large']}.",
                WIDTH - 32,
                8.4,
                GRAY,
            )
            y += h + 10
        return doc.finish()
