"""Тектоника выбранной точки. Модель PB2002 и региональная сетка GeoSystem v4."""

import json
import math
from functools import lru_cache

import h3
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import shape

from .catalog import ASSETS, ROOT

PLATE_NAMES = dict(
    AF="Африканская",
    AN="Антарктическая",
    SO="Сомалийская",
    IN="Индийская",
    AU="Австралийская",
    EU="Евразийская",
    NA="Северо-Американская",
    SA="Южно-Американская",
    NZ="Наска",
    PA="Тихоокеанская",
    AR="Аравийская",
    SU="Зондская",
    TI="Тимор",
    KE="Кермадек",
    TO="Тонга",
    NI="Ниуафооу",
    WL="Вудларк",
    MO="Маоке",
    SB="Южно-Бисмаркская",
    SS="Соломонова моря",
    NB="Северо-Бисмаркская",
    NH="Новогебридская",
    CA="Карибская",
    CO="Кокос",
    OK="Охотская",
    JF="Хуан-де-Фука",
    AP="Альтиплано",
    ND="Северо-Андская",
    ON="Окинава",
    PS="Филиппинского моря",
    AM="Амурская",
    CL="Каролинская",
    MA="Марианская",
    FT="Футуна",
    SC="Скотия",
    SL="Шетландская",
    AS="Эгейская",
    AT="Анатолийская",
    YA="Янцзы",
    BU="Бирманская",
    RI="Ривера",
    BH="Чендравасих",
    MS="Молуккского моря",
    BS="Моря Банда",
    MN="Манус",
    CR="Конвей",
    BR="Балморал",
    EA="Пасхи",
    JZ="Хуан-Фернандес",
    GP="Галапагосская",
    SW="Южно-Сандвичева",
    PM="Панамская",
)
TYPES = {
    "SUB": "Зона субдукции",
    "CCB": "Схождение континентальных плит",
    "CRB": "Континентальный рифт",
    "CTF": "Континентальный трансформный разлом",
    "OTF": "Океанический трансформный разлом",
    "OSR": "Срединно-океанический хребет",
    "OCB": "Схождение океанических плит",
}


def xyz(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.stack(
        (np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)), axis=-1
    )


@lru_cache(maxsize=1)
def layers():
    records = json.loads((ASSETS / "steps.json").read_text())
    coords = np.array([r[1:5] for r in records])
    a = xyz(coords[:, 0], coords[:, 1])
    b = xyz(coords[:, 2], coords[:, 3])
    # Направление касательной к короткой дуге большого круга в начальной точке.
    tangents = b - a * (a * b).sum(axis=1)[:, None]
    lengths = np.arctan2(np.linalg.norm(tangents, axis=1), (a * b).sum(axis=1))
    tangents /= np.maximum(1e-14, np.linalg.norm(tangents, axis=1))[:, None]
    plates = []
    for feature in json.loads((ASSETS / "plate_polygons.geojson").read_text())[
        "features"
    ]:
        geom = shapely.make_valid(shape(feature["geometry"]))
        shapely.prepare(geom)
        plates.append((feature["properties"]["Code"], geom))
    grid = pd.read_parquet(
        ROOT / "model/grid_static.parquet",
        columns=[
            "cell_id",
            "center_lat",
            "center_lon",
            "gsrm_ve_mm_year",
            "gsrm_vn_mm_year",
            "gsrm_node_distance_km",
        ],
    ).set_index("cell_id")
    return records, a, tangents, lengths, plates, grid


def regional(grid, cell):
    row = grid.loc[cell]
    east, north = float(row.gsrm_ve_mm_year), float(row.gsrm_vn_mm_year)
    if not math.isfinite(east + north):
        return None
    return dict(
        cell_id=cell,
        latitude=float(row.center_lat),
        longitude=float(row.center_lon),
        east_mm_year=round(east, 3),
        north_mm_year=round(north, 3),
        speed_mm_year=round(math.hypot(north, east), 3),
        azimuth_deg=round(math.degrees(math.atan2(east, north)) % 360, 2) % 360
        if north or east
        else None,
        node_distance_km=round(float(row.gsrm_node_distance_km), 1),
    )


def describe(site):
    records, a, tangents, lengths, plates, grid = layers()
    lat, lon = site.latitude, site.longitude
    point = xyz(lon, lat)
    # На каждом участке сравниваем проекцию на дугу с обоими концами.
    x, y = a @ point, tangents @ point
    t = np.arctan2(y, x)
    t = np.where(
        (t >= 0) & (t <= lengths),
        t,
        np.where(x >= x * np.cos(lengths) + y * np.sin(lengths), 0, lengths),
    )
    best = int(np.argmax(x * np.cos(t) + y * np.sin(t)))
    q = a[best] * np.cos(t[best]) + tangents[best] * np.sin(t[best])
    distance = 6371 * math.atan2(np.linalg.norm(np.cross(point, q)), point @ q)
    seq, _, _, _, _, pair, speed, divergence, slip, kind = records[best]
    codes = sorted({code for code, g in plates if shapely.intersects_xy(g, lon, lat)})
    cell = h3.latlng_to_cell(lat, lon, 3)
    return dict(
        latitude=lat,
        longitude=lon,
        plates=[dict(code=k, name=PLATE_NAMES[k]) for k in codes],
        boundary=dict(
            segment=int(seq),
            pair=pair,
            kind=kind,
            label=TYPES.get(kind, kind),
            distance_km=round(distance, 3),
            relative_mm_year=speed,
            divergence_mm_year=divergence,
            right_lateral_mm_year=slip,
            latitude=round(math.degrees(math.asin(np.clip(q[2], -1, 1))), 6),
            longitude=round(math.degrees(math.atan2(q[1], q[0])), 6),
        ),
        gsrm=regional(grid, cell),
        itrf=None,
        itrf_status="disabled",
        sources=["PB2002", "GSRM · GeoSystem v4"],
    )


def vectors(site, rings):
    grid = layers()[-1]
    return [
        v
        for k in h3.grid_disk(
            h3.latlng_to_cell(site.latitude, site.longitude, 3), rings
        )
        if (v := regional(grid, k))
    ]
