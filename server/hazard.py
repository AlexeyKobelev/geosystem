"""Годовая карта H3. Все координаты отображаются в км относительно площадки."""

from __future__ import annotations

import math
from functools import lru_cache

import h3
import numpy as np
from shapely import Point, Polygon, box

from .catalog import ROOT

R = 6371.0
WIDTH, HEIGHT, TOP, TOTAL = 1200, 760, 72, 988
EDGES = [0, 0.001, 0.01, 0.05, 0.1, 0.2, 0.4, 1.0]
COLORS = ["#33a778", "#93cd41", "#f9df24", "#ffad11", "#ff6512", "#ec233c", "#88094b"]
MISSING = "#d4dce4"
INK = "#192136"
ACCENT = "#2155cc"


def project(lon, lat, site):
    """Сферическая азимутальная равнопромежуточная проекция с центром на маркере."""
    phi0 = math.radians(site["latitude"])
    phi = np.radians(lat)
    delta = np.radians(np.asarray(lon) - site["longitude"])
    u = np.cos(phi) * np.sin(delta)
    v = math.cos(phi0) * np.sin(phi) - math.sin(phi0) * np.cos(phi) * np.cos(delta)
    w = math.sin(phi0) * np.sin(phi) + math.cos(phi0) * np.cos(phi) * np.cos(delta)
    length = np.hypot(u, v)
    angle = np.arctan2(length, w)
    scale = R * angle / np.maximum(length, 1e-14)
    # Антипод не попадает в локальную рамку.
    return np.where(angle > math.pi - 1e-8, 1e6, u * scale), v * scale


def region(site):
    if not site.get("polygon"):
        return Point(0, 0).buffer(site["radius_km"], quad_segs=96)
    # Уплотняем рёбра в долготе и широте, как в фильтре каталога.
    points = np.array(site["polygon"], float)
    points[:, 0] = (
        site["longitude"] + (points[:, 0] - site["longitude"] + 180) % 360 - 180
    )
    xy = np.array(Polygon(points).segmentize(0.1).exterior.coords)
    return Polygon(np.column_stack(project(xy[:, 0], xy[:, 1], site)))


def extent(site):
    x0, y0, x1, y1 = region(site).bounds
    # Для маленьких площадок показываем и соседние ячейки, без детализации модели.
    width = max(380, max(x1 - x0, (y1 - y0) * WIDTH / HEIGHT) * 1.30)
    return (x1 + x0) / 2, (y1 + y0) / 2, width


def neighbors(frame, site):
    """Выполняется внутри ML-сервиса на той же таблице, что дала прогноз маркера."""
    cx, cy, width = extent(site)
    x, y = project(
        frame.center_lon.to_numpy(float), frame.center_lat.to_numpy(float), site
    )
    # Запас на пересекающие границу кадра ячейки, в том числе пятиугольники.
    mask = (np.abs(x - cx) < width / 2 + 200) & (
        np.abs(y - cy) < width * HEIGHT / WIDTH / 2 + 200
    )
    subset = frame.loc[mask, ["p_m6", "mc_status_m6"]]
    return {
        str(k): [round(float(prob), 15), mc]
        for k, prob, mc in subset.itertuples(name=None)
    }


def snapshot(site, predictions, forecast):
    selected = forecast["values"]["cell_id"]
    cx, cy, width = extent(site)
    scale = WIDTH / width

    def pixels(x, y):
        return [
            round(WIDTH / 2 + (x - cx) * scale, 3),
            round(TOP + HEIGHT / 2 - (y - cy) * scale, 3),
        ]

    def path(poly):
        return [pixels(x, y) for x, y in list(poly.exterior.coords)[:-1]]

    area = region(site)
    if not area.is_valid:
        area = area.buffer(0)
    window = box(
        cx - width / 2,
        cy - HEIGHT / (2 * scale),
        cx + width / 2,
        cy + HEIGHT / (2 * scale),
    )
    cells = []
    for cid, (p, mc) in predictions.items():
        coords = np.array(h3.cell_to_boundary(cid))
        poly = Polygon(np.column_stack(project(coords[:, 1], coords[:, 0], site)))
        if not window.intersects(poly):
            continue
        ok = mc == "estimated_below_threshold"
        cells.append(
            dict(
                id=cid,
                probability=p if ok else None,
                mc_status=mc,
                inside=bool(area.intersects(poly)),
                points=path(poly),
            )
        )
    covered = [c for c in cells if c["inside"]]
    valid = [c for c in covered if c["probability"] is not None]
    marker = next(c for c in valid if c["id"] == selected)
    if not math.isclose(
        marker["probability"], forecast["values"]["p_m6"], abs_tol=1e-13
    ):
        raise ValueError("Оценки на карте и в расчёте площадки расходятся")
    marker["probability"] = forecast["values"]["p_m6"]
    outlines = [
        path(a) for a in getattr(area, "geoms", [area]) if isinstance(a, Polygon)
    ]
    return dict(
        year=site["year"],
        mw=6.0,
        resolution=3,
        cell_id=selected,
        width=WIDTH,
        height=TOTAL,
        top=TOP,
        bottom=TOP + HEIGHT,
        scale=scale,
        center=[cx, cy],
        site_xy=pixels(0, 0),
        outlines=outlines,
        cells=cells,
        bins=EDGES,
        colors=COLORS,
        missing_color=MISSING,
        intersecting=len(covered),
        valid=len(valid),
        missing=len(covered) - len(valid),
        minimum=min(c["probability"] for c in valid),
        maximum=max(c["probability"] for c in valid),
    )


@lru_cache(maxsize=1)
def geography():
    """Локальный слой Natural Earth из комплекта карты. Сеть не требуется."""
    with np.load(ROOT / "assets/shores.npz", allow_pickle=False) as data:
        return data["segments"].astype(float)


def rate(p, digits=2):
    if p is None:
        return "Нет данных"
    if 0 < p < 10 ** (-digits) / 100:
        return (
            "<"
            + format(10 ** (-digits), "." + str(digits) + "f").replace(".", ",")
            + " %"
        )
    return f"{p * 100:.{digits}f}".replace(".", ",") + " %"


def interactive(layer):
    """Добавляем координаты Leaflet и для снимков версии 2.2 без пересчёта модели."""
    for cell in layer["cells"]:
        cell["latlngs"] = h3.cell_to_boundary(cell["id"])
    return layer
