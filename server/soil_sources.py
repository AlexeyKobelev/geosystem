"""Интеграции data-collector. USGS ShakeMap SVEL и ISRIC SoilGrids."""

import hashlib
import json
import logging
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from xml.etree import ElementTree

import httpx
import numpy as np

from . import catalog
from .soil_atlas import regional_profile
from .geosources import cached
from .soil import DEPTHS, FACTORS, distance
from .sources import USGS, SourceError

ISRIC = "https://rest.isric.org/soilgrids/v2.0/properties/query"
GRID_URL = re.compile(
    r"https://earthquake\.usgs\.gov/product/shakemap/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/[0-9]+/download/grid\.xml"
)
MAX_GRID = 40 * 1024 * 1024
log = logging.getLogger("uvicorn.error")
pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="soil")


def parse_shakemap(raw, url):
    """Читаем только координаты узлов и SVEL. Значения PGA события не используются."""
    if not GRID_URL.fullmatch(url) or len(raw) > MAX_GRID:
        raise ValueError("Неизвестный источник сетки")
    pos = raw.find(b"<grid_data>")
    if not 0 < pos < 32768 or b"<!" in raw[:pos]:
        raise ValueError("Некорректный заголовок ShakeMap")
    try:
        root = ElementTree.fromstring(raw[:pos] + b"</shakemap_grid>")
    except ElementTree.ParseError as exc:
        raise ValueError("Ошибка формата ShakeMap") from exc
    spec = root.find("{*}grid_specification").attrib
    fields = root.findall("{*}grid_field")
    indexes = {x.attrib["name"]: int(x.attrib["index"]) - 1 for x in fields}
    if not any(x.get("name") == "SVEL" and x.get("units") == "m/s" for x in fields):
        raise ValueError("Нет SVEL в м/с")
    ny, nx = int(spec["nlat"]), int(spec["nlon"])
    if not (
        2 <= ny <= 5000 and 2 <= nx <= 5000 and nx * ny <= 700000 and len(fields) <= 50
    ):
        raise ValueError("Размер сетки вне диапазона")
    content = raw[pos + 11 :].partition(b"</grid_data>")
    if not content[1]:
        raise ValueError("Обрыв сетки")
    arr = np.fromstring(content[0], sep=" ", dtype=np.float64).reshape(
        ny, nx, len(fields)
    )
    lats = arr[:, 0, indexes["LAT"]]
    lons = arr[0, :, indexes["LON"]]
    if not (
        np.all(np.diff(lats) < 0)
        and np.all(np.diff(lons) > 0)
        and np.all(np.abs(lats) <= 90)
        and np.all(np.abs(lons) <= 360)
        and np.allclose(lats[:, None], arr[:, :, indexes["LAT"]])
        and np.allclose(lons, arr[:, :, indexes["LON"]])
    ):
        raise ValueError("Координаты сетки не согласованы")
    values = arr[:, :, indexes["SVEL"]].copy()
    values[(values <= 0) | (values > 6000) | ~np.isfinite(values)] = np.nan
    meta = dict(
        event_id=root.attrib["event_id"],
        version=root.attrib["shakemap_version"],
        processed=root.attrib["process_timestamp"],
        url=url,
        sha256=hashlib.sha256(raw).hexdigest(),
        retrieved=catalog.stamp(catalog.utcnow()),
    )
    return dict(lats=lats.copy(), lons=lons.copy(), values=values, meta=meta)


def sample_grid(grid, site):
    y, x, values = grid["lats"], grid["lons"], grid["values"]
    lon = site.longitude + 360 * round(((x[0] + x[-1]) / 2 - site.longitude) / 360)
    if not (x[0] <= lon <= x[-1] and y[-1] <= site.latitude <= y[0]):
        return None
    i, j = int(np.argmin(abs(y - site.latitude))), int(np.argmin(abs(x - lon)))
    v = float(values[i, j])
    if not math.isfinite(v):
        return None
    step_y = distance(y[0], lon, y[-1], lon) / (len(y) - 1)
    step_x = distance(y[i], x[j], y[i], x[j - 1 if j else 1])
    offset = distance(site.latitude, lon, y[i], x[j])
    # Не интерпретируем условную скорость опорной породы, морской фон
    # и слишком грубые сетки как надёжную оценку основания.
    if v in (600, 760) or offset > 3 or max(step_x, step_y) > 5:
        return None

    def cell(a, b):
        if not (0 <= a < len(y) and 0 <= b < len(x)):
            return None
        val = float(values[a, b])
        return val if math.isfinite(val) and val not in (600, 760) else None

    return dict(
        **grid["meta"],
        vs30=v,
        node_lat=float(y[i]),
        node_lon=round((float(x[j]) + 180) % 360 - 180, 5),
        offset_km=round(offset, 3),
        dx_km=round(step_x, 3),
        dy_km=round(step_y, 3),
        window=[[cell(a, b) for b in range(j - 5, j + 6)] for a in range(i - 5, i + 6)],
    )


def profile_rows(raw):
    """Средние по слоям. Нулевые маски WCS не являются нулевой долей песка."""
    rows = []
    for depth in DEPTHS:
        values = {}
        for prop, scale in FACTORS.items():
            n = raw.get((prop, depth))
            if n is not None and (
                not isinstance(n, (int, float)) or not math.isfinite(n)
            ):
                raise ValueError("Неверное значение слоя")
            valid = n is not None and (
                0 < n <= 400 if prop == "bdod" else 0 <= n <= 1000
            )
            values[prop] = round(n / scale, 2) if valid else None
        parts = [values[k] for k in ("sand", "silt", "clay")]
        if None in parts or abs(sum(parts) - 100) > 0.21:
            values.update(sand=None, silt=None, clay=None)
        rows.append(dict(depth_cm=depth, **values))
    return (
        rows
        if any(r["sand"] is not None or r["bdod"] is not None for r in rows)
        else []
    )


def parse_profile(obj, site):
    lon, lat = obj["geometry"]["coordinates"][:2]
    if not (abs(lon - site.longitude) < 0.00001 and abs(lat - site.latitude) < 0.00001):
        raise ValueError("Ответ для другой площадки")
    raw = {}
    for layer in obj["properties"]["layers"]:
        k = layer["name"]
        if k not in FACTORS:
            continue
        unit = layer["unit_measure"]
        if unit["d_factor"] != FACTORS[k] or unit["mapped_units"] not in (
            ("cg/cm³", "cg/cm3") if k == "bdod" else ("g/kg",)
        ):
            raise ValueError("Сменились единицы измерения SoilGrids")
        for d in layer["depths"]:
            level = d["range"]
            depth = f"{level['top_depth']}-{level['bottom_depth']}"
            if level["unit_depth"] == "cm" and depth in DEPTHS:
                raw[k, depth] = d["values"]["mean"]
    if not raw:
        raise ValueError("Не найдены слои")
    rows = profile_rows(raw)
    if not rows:
        return None
    return dict(
        profile=rows,
        product="SoilGrids 2.0 · REST",
        retrieved=catalog.stamp(catalog.utcnow()),
        url=ISRIC,
    )


@lru_cache(maxsize=20)
def _load(path, stamp):
    with np.load(path, allow_pickle=False) as file:
        data = dict(file)
        data["meta"] = json.loads(str(data["meta"]))
        return data


def local(name, site):
    masked = False
    for folder in (catalog.DB.parent, catalog.ASSETS):
        path = folder / f"soil_{name}.npz"
        if not path.exists():
            continue
        grid = _load(path, path.stat().st_mtime_ns)
        if name == "usgs":
            y, x = grid["lats"], grid["lons"]
            lon = site.longitude + 360 * round(
                ((x[0] + x[-1]) / 2 - site.longitude) / 360
            )
            if x[0] <= lon <= x[-1] and y[-1] <= site.latitude <= y[0]:
                match = sample_grid(grid, site)
                if match:
                    return match
                masked = True
        else:
            meta = grid["meta"]
            west, south, east, north = meta["bounds"]
            if not (west <= site.longitude < east and south < site.latitude <= north):
                continue
            h, w = grid["values"].shape[-2:]
            i = int((north - site.latitude) / (north - south) * h)
            j = int((site.longitude - west) / (east - west) * w)
            rows = profile_rows(
                {
                    (p, d): int(grid["values"][a, b, i, j])
                    for a, p in enumerate(FACTORS)
                    for b, d in enumerate(DEPTHS)
                }
            )
            if rows:
                return dict(**meta, profile=rows)
            masked = True
    if name == "usgs" and 22 <= site.latitude <= 47 and 121 <= site.longitude <= 149:
        candidates = []
        for path in sorted(catalog.ASSETS.glob("soil_jp_*.npz")):
            grid = _load(path, path.stat().st_mtime_ns)
            match = sample_grid(grid, site)
            if match:
                candidates.append(match)
        if candidates:
            return max(
                candidates, key=lambda v: (-max(v["dx_km"], v["dy_km"]), v["processed"])
            )
    return {} if masked else None


def get(url, params=None, limit=1024 * 1024, deadline=None):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise SourceError("Истекло время ожидания грунтов")
    with httpx.stream(
        "GET",
        url,
        params=params,
        timeout=min(remaining, 12),
        headers={"User-Agent": "GeoSystem-Course/2.3"},
    ) as res:
        res.raise_for_status()
        if res.status_code == 204:
            return None
        buf = bytearray()
        for block in res.iter_bytes():
            if len(buf) + len(block) > limit or time.monotonic() > deadline:
                raise SourceError("Превышен лимит ответа для грунтов")
            buf.extend(block)
    return bytes(buf)


def online_usgs(site, deadline):
    params = dict(
        format="geojson",
        latitude=site.latitude,
        longitude=site.longitude,
        maxradiuskm=150,
        producttype="shakemap",
        starttime="2016-01-01",
        minmagnitude=4.5,
        limit=12,
        orderby="time",
    )
    records = json.loads(get(USGS, params, deadline=deadline) or b'{"features":[]}')[
        "features"
    ]

    def dist(f):
        lon, lat = f["geometry"]["coordinates"][:2]
        return distance(site.latitude, site.longitude, lat, lon)

    for event in sorted(records, key=dist)[:2]:
        detail = json.loads(
            get(USGS, dict(format="geojson", eventid=event["id"]), deadline=deadline)
        )
        products = detail["properties"]["products"].get("shakemap", [])
        for product in products[:1]:
            item = product["contents"].get("download/grid.xml")
            if (
                not item
                or item["length"] > MAX_GRID
                or not GRID_URL.fullmatch(item["url"])
            ):
                continue
            raw = get(item["url"], limit=MAX_GRID, deadline=deadline)
            if not raw or len(raw) != item["length"]:
                continue
            grid = parse_shakemap(raw, item["url"])
            y, x = grid["lats"], grid["lons"]
            lon = site.longitude + 360 * round(
                ((x[0] + x[-1]) / 2 - site.longitude) / 360
            )
            if x[0] <= lon <= x[-1] and y[-1] <= site.latitude <= y[0]:
                match = sample_grid(grid, site)
                if match:
                    return match
    return None


def online_isric(site, deadline):
    params = dict(
        lon=site.longitude, lat=site.latitude, property=list(FACTORS), value="mean"
    )
    obj = json.loads(get(ISRIC, params, deadline=deadline))
    return parse_profile(obj, site)


def has_fractions(data):
    return any(r.get("sand") is not None for r in (data or {}).get("profile", []))


def lookup(name, site):
    try:
        fallback = local(name, site)
    except (OSError, ValueError, KeyError, IndexError):
        log.exception("Ошибка локального слоя %s", name)
        fallback = None
    key = f"v1/{site.latitude:.7f}/{site.longitude:.7f}"
    fetch = online_usgs if name == "usgs" else online_isric
    try:
        data, status = cached(
            name,
            key,
            lambda: fetch(site, time.monotonic() + 18),
            30 * 86400,
            offline=not site.include_soil,
        )
    except SourceError:
        return dict(
            data=fallback or None, status="fallback" if fallback else "unavailable"
        )
    if fallback and (
        status in ("offline", "stale")
        or not data
        or (name == "isric" and not has_fractions(data) and has_fractions(fallback))
    ):
        return dict(
            data=fallback, status="local" if status == "offline" else "fallback"
        )
    if status == "offline":
        return dict(data=None, status="outside" if fallback is None else "no_data")
    return dict(data=data, status=status if data else "no_data")


def collect(site):
    tasks = {k: pool.submit(lookup, k, site) for k in ("usgs", "isric")}
    deadline = time.monotonic() + 23
    result = {}
    for k, fut in tasks.items():
        try:
            result[k] = fut.result(timeout=max(0, deadline - time.monotonic()))
        except Exception:
            fut.cancel()
            log.exception("Не удалось получить слой %s", k)
            try:
                backup = local(k, site)
            except Exception:
                backup = None
            result[k] = dict(
                status="fallback" if backup else "unavailable", data=backup or None
            )
    primary = result["isric"]
    if not has_fractions(primary["data"]):
        try:
            regional = regional_profile(site)
            if regional:
                result["isric"] = dict(
                    status="regional", primary_status=primary["status"], data=regional
                )
        except (OSError, ValueError, KeyError, IndexError):
            log.exception("Нет обзорного слоя SoilGrids")
    return result
