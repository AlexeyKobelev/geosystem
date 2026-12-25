"""Адресный поиск и модельное движение. Вызываются только сборщиком."""

import hashlib
import json
import math
import os
import threading
import time

import httpx

from . import catalog
from .sources import SourceError

PHOTON = os.getenv("PHOTON_URL", "https://photon.komoot.io/api")
EARTHSCOPE = "https://www.unavco.org/software/geodetic-utilities/plate-motion-calculator/plate-motion/model"
locks = {name: threading.Lock() for name in ("photon", "itrf", "usgs", "isric")}
last = {key: 0.0 for key in locks}


def cached(kind, key, provider, ttl, offline=False):
    digest = hashlib.sha256((kind + key).encode()).hexdigest()
    with locks[kind]:
        with catalog.connection() as db:
            row = db.execute(
                "SELECT payload,ts FROM lookup_cache WHERE key=?", (digest,)
            ).fetchone()
        if row and time.time() - row["ts"] < (
            3600 if row["payload"] == "null" else ttl
        ):
            return json.loads(row["payload"]), "cached"
        if offline:
            return None, "offline"
        if last[kind] and time.monotonic() - last[kind] < 1.05:
            time.sleep(max(0, 1.05 - time.monotonic() + last[kind]))
        last[kind] = time.monotonic()
        try:
            data = provider()
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            IndexError,
            OverflowError,
            httpx.HTTPError,
            SourceError,
        ) as err:
            if row:
                return json.loads(row["payload"]), "stale"
            raise SourceError(
                "Внешний источник временно недоступен или вернул некорректный ответ."
            ) from err
        with catalog.connection(True) as db:
            db.execute(
                "INSERT OR REPLACE INTO lookup_cache VALUES(?,?,?,?)",
                (digest, kind, json.dumps(data, allow_nan=False), time.time()),
            )
            db.execute(
                "DELETE FROM lookup_cache WHERE ts<?", (time.time() - 90 * 86400,)
            )
        return data, "updated"


def remote(method, url, **kwargs):
    with httpx.stream(
        method,
        url,
        headers={"User-Agent": "GeoSystem-Seismic-Course/2.0"},
        timeout=httpx.Timeout(9, connect=4),
        **kwargs,
    ) as res:
        res.raise_for_status()
        body = bytearray()
        for chunk in res.iter_bytes():
            body.extend(chunk)
            if len(body) > 512000:
                raise SourceError("Слишком большой ответ")
    return json.loads(body)


def parse_photon(data):
    items = []
    for f in data["features"][:6]:
        if f["geometry"]["type"] != "Point":
            continue
        lon, lat = map(float, f["geometry"]["coordinates"][:2])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        p = f["properties"]
        street = " ".join(str(p[k]) for k in ("street", "housenumber") if p.get(k))
        parts = [
            p.get("name"),
            street,
            p.get("district"),
            p.get("city"),
            p.get("state"),
            p.get("country"),
        ]
        label = ", ".join(dict.fromkeys(str(part) for part in parts if part))[:340]
        if label and not any(
            i["label"] == label and i["latitude"] == lat and i["longitude"] == lon
            for i in items
        ):
            items.append(
                dict(
                    label=label,
                    latitude=lat,
                    longitude=lon,
                    kind=p.get("type") or "place",
                    house_number=p.get("housenumber"),
                )
            )
    return items


def search(query):
    q = " ".join(query.split())
    items, status = cached(
        "photon",
        PHOTON + q.casefold(),
        lambda: parse_photon(remote("GET", PHOTON, params={"q": q, "limit": 6})),
        86400,
    )
    return dict(items=items, source="Photon / OpenStreetMap", status=status)


def parse_motion(data, lat, lon):
    row = data["results"][0]
    if row["model"] != "ITRF2020" or not str(row["plate_reference"]).endswith("(NNR)"):
        raise ValueError("Неожиданная опорная система")
    if not (
        abs(float(row["lat_deg"]) - lat) < 0.00001
        and abs((float(row["lon_deg"]) - lon + 180) % 360 - 180) < 0.00001
    ):
        raise ValueError("Другие координаты")
    e, n, speed, azimuth = [
        float(row[k])
        for k in (
            "e_vel_mm_yr",
            "n_vel_mm_yr",
            "magnitude_mm_yr",
            "azimuth_cw_from_n_deg",
        )
    ]
    if not (
        all(math.isfinite(x) for x in (e, n, speed, azimuth))
        and 0 <= azimuth <= 360
        and speed >= 0
        and abs(math.hypot(n, e) - speed) < 0.05
    ):
        raise ValueError("Неверные компоненты движения")
    return dict(
        model=row["model"],
        reference=row["plate_reference"],
        east_mm_year=e,
        north_mm_year=n,
        speed_mm_year=speed,
        azimuth_deg=azimuth % 360 if speed else None,
        retrieved=catalog.stamp(catalog.utcnow()),
    )


def motion(site):
    lat, lon = round(site.latitude, 6), round(site.longitude, 6)
    params = dict(lat=lat, lon=lon, model="itrf2020", reference="NNR", format="json")
    info, status = cached(
        "itrf",
        json.dumps(params),
        lambda: parse_motion(remote("POST", EARTHSCOPE, data=params), lat, lon),
        30 * 86400,
    )
    return dict(itrf=info, itrf_status=status)
