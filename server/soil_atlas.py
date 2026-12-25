"""Обзорная сетка ISRIC. Условия в окрестностях не входят в признаки участка."""

from functools import lru_cache
import json
import math
import numpy as np
from pyproj import Proj
from .catalog import ASSETS
from .soil import distance, DEPTHS

PROJECTION = Proj("+proj=igh +datum=WGS84 +units=m")
WEST, NORTH, STEP = -19949750, 8361000, 10000
MAX_OFFSET = 30


@lru_cache(maxsize=1)
def atlas():
    meta = json.loads((ASSETS / "soil_world.json").read_text())
    with np.load(ASSETS / "soil_world.npz", allow_pickle=False) as data:
        return data["values"], meta


def regional_profile(site):
    lon, lat = site.longitude, site.latitude
    x, y = PROJECTION(lon, lat)
    if not math.isfinite(x + y):
        return None
    row, col = math.floor((NORTH - y) / STEP), math.floor((x - WEST) / STEP)
    values, meta = atlas()
    h, w = values.shape[-2:]
    candidates = []
    for i in range(max(row - 3, 0), min(row + 4, h)):
        for j in range(max(col - 3, 0), min(col + 4, w)):
            if not np.all(values[:, 2, i, j]):
                continue
            cx, cy = PROJECTION(
                WEST + (j + 0.5) * STEP, NORTH - (i + 0.5) * STEP, inverse=True
            )
            if not math.isfinite(cx + cy):
                continue
            km = distance(lat, lon, cy, cx)
            if km <= MAX_OFFSET:
                candidates.append((km, i, j, cy, cx))
    if not candidates:
        return None
    km, i, j, cy, cx = min(candidates)
    rows = []
    for depth, parts in zip(DEPTHS, values[:, :, i, j]):
        a, b, d = map(int, parts)
        rows.append(
            dict(depth_cm=depth, sand=a, silt=b, clay=100 - a - b, bdod=d / 100)
        )
    return dict(
        profile=rows,
        product="SoilGrids · обзор 10 км",
        url=meta["source"],
        retrieved=meta["retrieved"],
        scope="regional",
        resolution_km=10,
        offset_km=round(km, 2),
        node_lat=round(cy, 5),
        node_lon=round(cx, 5),
    )
