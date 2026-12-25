"""Локальная подложка Natural Earth для тайлов и печати."""

from functools import lru_cache
from threading import Lock
from io import BytesIO
import json
import numpy as np
from PIL import Image, ImageDraw
from pyproj import Proj
from scipy.ndimage import map_coordinates
from .catalog import ASSETS, ROOT
from .hazard import R, WIDTH, HEIGHT, project, geography

_lock = Lock()


@lru_cache(maxsize=1)
def _relief():
    with Image.open(ASSETS / "relief.jpg") as img:
        return np.asarray(img)


def sample(lon, lat):
    with _lock:
        world = _relief()
    h, w = world.shape[:2]
    coords = np.broadcast_arrays(
        (90 - lat) * (h / 180) - 0.5, ((180 + lon) % 360) * (w / 360) - 0.5
    )
    channels = [
        map_coordinates(world[:, :, i], coords, order=1, mode="nearest")
        for i in range(3)
    ]
    return Image.fromarray(np.stack(channels, axis=-1))


@lru_cache(maxsize=1)
def _outlines():
    # Метры проекции не нужны, нормируем весь мир к диапазону 0–1.
    segments = geography()
    lon = segments[:, :, 0]
    lat = segments[:, :, 1].clip(-85.051129, 85.051129)
    xs = (lon + 180) / 360
    ys = (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) * 0.5
    lines = np.column_stack([xs[:, 0], ys[:, 0], xs[:, 1], ys[:, 1]])
    return (
        lines,
        np.minimum(xs[:, 0], xs[:, 1]),
        np.maximum(xs[:, 0], xs[:, 1]),
        np.minimum(ys[:, 0], ys[:, 1]),
        np.maximum(ys[:, 0], ys[:, 1]),
    )


@lru_cache(maxsize=256)
def tile(z, x, y):
    # Ровно центры пикселей в проекции Leaflet EPSG:3857.
    u = (np.arange(256) + 0.5) / 256
    n = 2**z
    lon = (x + u) * 360 / n - 180
    lat = np.rad2deg(np.arctan(np.sinh(np.pi * (1 - 2 * (y + u) / n))))
    out = BytesIO()
    image = sample(lon[None, :], lat[:, None])
    if z >= 5:
        with _lock:
            lines, west, east, north, south = _outlines()
        visible = (
            (east >= x / n)
            & (west <= (x + 1) / n)
            & (south >= y / n)
            & (north <= (y + 1) / n)
            & (east - west < 0.5)
        )
        screen = (lines[visible] * n - [x, y, x, y]) * 512
        overlay = Image.new("L", (512, 512))
        draw = ImageDraw.Draw(overlay)
        for seg in screen:
            draw.line(tuple(seg), fill=195, width=2)
        image.paste(
            (50, 85, 106),
            (0, 0, 256, 256),
            overlay.resize((256, 256), Image.Resampling.LANCZOS),
        )
    image.save(out, format="JPEG", quality=90)
    return out.getvalue()


def print_map(site, data):
    inverse = Proj(
        proj="aeqd",
        lat_0=site["latitude"],
        lon_0=site["longitude"],
        R=R * 1000,
        units="km",
    )
    cx, cy = data["center"]
    x, y = np.meshgrid(
        cx + (np.arange(WIDTH) + 0.5 - WIDTH / 2) / data["scale"],
        cy + (HEIGHT / 2 - 0.5 - np.arange(HEIGHT)) / data["scale"],
    )
    return sample(*inverse(x, y, inverse=True))


@lru_cache(maxsize=1)
def names():
    cities = json.loads((ROOT / "web/places.json").read_text(encoding="utf-8"))
    return (
        [p[0] for p in cities],
        np.array([p[4] for p in cities]),
        np.array([p[3] for p in cities]),
    )


def visible_names(site, data):
    labels, lons, lats = names()
    x, y = project(lons, lats, site)
    x = WIDTH / 2 + (x - data["center"][0]) * data["scale"]
    y = HEIGHT / 2 - (y - data["center"][1]) * data["scale"]
    for i in np.flatnonzero((x > 10) & (x < WIDTH - 10) & (y > 22) & (y < HEIGHT - 22)):
        yield labels[i], float(x[i]), float(y[i]) + data["top"]
