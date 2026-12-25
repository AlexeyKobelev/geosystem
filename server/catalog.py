"""Проверка каталогов, журнал загрузок и версионирование годовых срезов."""

import csv
import gzip
import hashlib
import io
import json
import math
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import h3
import numpy as np

from .sources import today

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
DB = Path(os.getenv("GEOSYSTEM_DB", str(ROOT / "data" / "catalog.db")))
CURVES = json.loads((ASSETS / "curves.json").read_text())
SNAPSHOT = json.loads((ASSETS / "snapshot.json").read_text())
FIELDS = "source,id,time,updated,latitude,longitude,depth,mag,mag_type,mw,cell_id,year"
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
source TEXT,id TEXT,time TEXT,updated TEXT,latitude REAL,longitude REAL,depth REAL,
mag REAL,mag_type TEXT,mw REAL,cell_id TEXT,year INTEGER,PRIMARY KEY(source,id));
CREATE INDEX IF NOT EXISTS date_idx ON events(source,time);
CREATE TABLE IF NOT EXISTS imports (
revision INTEGER PRIMARY KEY, created TEXT, source TEXT, origin TEXT,
received INTEGER,changed INTEGER,unknown_mw INTEGER,sha256 TEXT);
CREATE TABLE IF NOT EXISTS closed (year INTEGER PRIMARY KEY, sha256 TEXT, created TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS lookup_cache (key TEXT PRIMARY KEY,provider TEXT,payload TEXT,ts REAL);
CREATE TABLE IF NOT EXISTS assessments (id TEXT PRIMARY KEY,created TEXT,result TEXT);
CREATE TABLE IF NOT EXISTS hazard_maps (
assessment_id TEXT PRIMARY KEY REFERENCES assessments(id), png BLOB NOT NULL, snapshot TEXT NOT NULL);
"""


def utcnow():
    return datetime.now(timezone.utc)


def stamp(t):
    return (
        t.astimezone(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


@contextmanager
def connection(write=False):
    with closing(sqlite3.connect(DB, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db


def init():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=30)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        if db.execute("SELECT 1 FROM imports WHERE origin='snapshot'").fetchone():
            return
    buf = (ASSETS / "usgs_2026.csv.gz").read_bytes()
    if hashlib.sha256(buf).hexdigest() != SNAPSHOT["sha256"]:
        raise RuntimeError("Нарушена целостность снимка USGS")
    ingest(gzip.decompress(buf), "csv", "usgs", "snapshot")


def parse_time(value):
    dt = (
        datetime.fromtimestamp(value / 1000, timezone.utc)
        if type(value) in (float, int)
        else datetime.fromisoformat(value)
    )
    if dt.tzinfo is None or dt > utcnow() + timedelta(minutes=5):
        raise ValueError("Нужна фактическая дата со смещением UTC")
    return dt.astimezone(timezone.utc)


def geo_rows(doc, source):
    if doc.get("type") != "FeatureCollection" or not isinstance(
        doc.get("features"), list
    ):
        raise ValueError("Ожидается GeoJSON FeatureCollection")
    for item in doc["features"]:
        p = item["properties"]
        g = item["geometry"]
        if g["type"] != "Point":
            raise ValueError("Ожидается геометрия Point")
        lon, lat, *z = g["coordinates"]
        if source == "emsc":
            yield dict(
                id=item["id"],
                time=p["time"],
                updated=p["lastupdate"],
                latitude=lat,
                longitude=lon,
                depth=p["depth"],
                mag=p["mag"],
                magType=p["magtype"],
                type="earthquake" if p["evtype"] == "ke" else "other",
            )
        else:
            yield dict(
                p,
                id=item.get("id") or p.get("id"),
                latitude=lat,
                longitude=lon,
                depth=z[0] if z else p["depth"],
            )


def number(v, lo, hi, name):
    x = float(v)
    if type(v) is bool or not (lo <= x <= hi):
        raise ValueError(f"Некорректное поле {name}")
    return x


def parse(raw, fmt, source):
    if not raw:
        raise ValueError("Файл пуст")
    i = 0
    try:
        text = raw.decode("utf-8-sig")
        if fmt == "csv":
            reader = csv.DictReader(io.StringIO(text), strict=True)
            if not reader.fieldnames or len(set(reader.fieldnames)) != len(
                reader.fieldnames
            ):
                raise ValueError("Проверьте заголовок CSV")
        else:
            reader = geo_rows(json.loads(text), source)
        rows = []
        for i, r in enumerate(reader, 1):
            if i > 50000:
                raise ValueError("Максимум 50 000 строк")
            if fmt == "csv" and (None in r or None in r.values()):
                raise ValueError("Число полей строки не совпадает с заголовком CSV")
            if r.get("type", "earthquake") != "earthquake":
                continue
            key = r["id"].strip()
            if not key or len(key) > 100:
                raise ValueError("Проверьте id")
            t = parse_time(r["time"])
            if t.year < 2026:
                raise ValueError("История до 2026 года зафиксирована в пакете v4")
            updated = parse_time(r.get("updated") or r["time"])
            lat = number(r["latitude"], -90, 90, "latitude")
            lon = number(r["longitude"], -180, 180, "longitude")
            depth = number(r["depth"], -20, 800, "depth")
            mag = number(r["mag"], -5, 10, "mag")
            kind = r["magType"].strip().lower()
            if not 0 < len(kind) <= 20:
                raise ValueError("Не указана шкала magType")
            mw = None
            if source == "usgs" and kind in CURVES:
                v = float(np.interp(mag, *CURVES[kind], left=np.nan, right=np.nan))
                mw = v if math.isfinite(v) else None
            rows.append(
                (
                    source,
                    key,
                    stamp(t),
                    stamp(updated),
                    lat,
                    lon,
                    depth,
                    mag,
                    kind,
                    mw,
                    h3.latlng_to_cell(lat, lon, 3),
                    t.year,
                )
            )
        if not rows:
            raise ValueError("Нет строк с землетрясениями")
        return rows
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OverflowError,
        OSError,
        csv.Error,
        RecursionError,
    ) as ex:
        detail = (
            str(ex)[:140]
            if isinstance(ex, (ValueError, KeyError))
            else "Проверьте формат записи"
        )
        raise ValueError(f"Ошибка каталога около записи {i or 1}. {detail}") from ex


def revision(db):
    return db.execute(
        "SELECT coalesce(max(revision),0) FROM imports WHERE source='usgs' AND changed>0"
    ).fetchone()[0]


def ingest(raw, fmt, source, origin):
    rows = parse(raw, fmt, source)
    if origin.startswith("fdsn") and len(rows) >= 20000:
        raise ValueError("Возможное усечение каталога. Уменьшите период.")
    digest = hashlib.sha256(raw).hexdigest()
    with connection(True) as db:
        until = db.execute("SELECT coalesce(max(year),2025) FROM closed").fetchone()[0]
        if source == "usgs" and any(r[-1] <= until for r in rows):
            raise ValueError("Импорт затрагивает уже закрытый год")
        if (
            source == "usgs"
            and until > 2025
            and any(
                db.execute(
                    "SELECT 1 FROM events WHERE source='usgs' AND id=? AND year<=?",
                    (r[1], until),
                ).fetchone()
                for r in rows
            )
        ):
            raise ValueError("Нельзя перенести событие из закрытого года")
        db.executemany(
            f"""INSERT INTO events({FIELDS}) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(source,id) DO UPDATE SET time=excluded.time,updated=excluded.updated,
        latitude=excluded.latitude,longitude=excluded.longitude,depth=excluded.depth,
        mag=excluded.mag,mag_type=excluded.mag_type,mw=excluded.mw,cell_id=excluded.cell_id,year=excluded.year
        WHERE excluded.updated>events.updated""",
            rows,
        )
        changed = db.total_changes
        unknown = sum(r[9] is None for r in rows) if source == "usgs" else None
        cursor = db.execute(
            "INSERT INTO imports VALUES(NULL,?,?,?,?,?,?,?)",
            (stamp(utcnow()), source, origin, len(rows), changed, unknown, digest),
        )
        return dict(
            db.execute(
                "SELECT * FROM imports WHERE revision=?", (cursor.lastrowid,)
            ).fetchone()
        )


def closure_stats(db, year):
    records = db.execute(
        "SELECT * FROM events WHERE source='usgs' AND year=? AND mag>=4 ORDER BY id",
        (year,),
    ).fetchall()
    digest = hashlib.sha256()
    for r in records:
        digest.update((json.dumps(tuple(r)) + "\n").encode())
    return dict(
        year=year,
        sha256=digest.hexdigest(),
        count=len(records),
        unknown_mw=sum(r["mw"] is None for r in records),
        months=sorted(set(r["time"][5:7] for r in records)),
    )


def seal(year, digest, note):
    with connection(True) as db:
        if year >= today().year:
            raise ValueError("Нельзя закрыть незавершённый год")
        prev = db.execute("SELECT coalesce(max(year),2025) FROM closed").fetchone()[0]
        if year != prev + 1:
            raise ValueError("Годы закрываются последовательно")
        info = closure_stats(db, year)
        if len(info["months"]) != 12 or info["sha256"] != digest or not note.strip():
            raise ValueError("Проверьте все месяцы, хеш и основание проверки полноты")
        db.execute(
            "INSERT INTO closed VALUES(?,?,?,?)", (year, digest, stamp(utcnow()), note)
        )
