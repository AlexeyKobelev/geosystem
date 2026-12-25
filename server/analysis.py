"""Аналитика по кругу или контуру. Границы ячеек модели от радиуса не зависят."""

import json
from functools import lru_cache

import numpy as np
import pandas as pd
import shapely

from . import catalog
from .sources import today


@lru_cache(maxsize=1)
def history():
    data = pd.read_parquet(catalog.ROOT / "model/events_history.parquet")
    data["source"] = np.where(data.year < 2025, "gem", "usgs_v4")
    return data


def query(site):
    polygon = site.geometry()
    if polygon is not None:
        low, high = polygon.bounds[1], polygon.bounds[3]
    else:
        low, high = (
            site.latitude - site.radius_km / 110,
            site.latitude + site.radius_km / 110,
        )
    with catalog.connection() as db:
        records = pd.read_sql_query(
            """SELECT year,time,id,source,latitude,longitude,depth,mw AS magnitude,cell_id
        FROM events WHERE source='usgs' AND mag>=4 AND year BETWEEN ? AND ?
        AND latitude BETWEEN ? AND ? ORDER BY time DESC""",
            db,
            params=(
                site.start_year,
                site.end_year,
                low,
                high,
            ),
        )
        rev = catalog.revision(db)
        last = db.execute(
            "SELECT max(time) FROM events WHERE source='usgs'"
        ).fetchone()[0]
        seals = [r[0] for r in db.execute("SELECT year FROM closed")]
    old = history()
    old = old.loc[
        old.year.between(site.start_year, site.end_year)
        & old.latitude.between(low, high)
    ]
    data = pd.concat([records, old], ignore_index=True) if len(records) else old.copy()
    delta = np.deg2rad(data.latitude - site.latitude)
    dlon = np.deg2rad(data.longitude - site.longitude)
    a = (
        np.sin(delta / 2) ** 2
        + np.cos(np.deg2rad(site.latitude))
        * np.cos(np.deg2rad(data.latitude))
        * np.sin(dlon / 2) ** 2
    )
    data["distance_km"] = 12742 * np.arcsin(np.sqrt(a.clip(0, 1)))
    if polygon is None:
        data = data.loc[data.distance_km <= site.radius_km]
    else:
        lon = site.longitude + (data.longitude - site.longitude + 180) % 360 - 180
        data = data.loc[
            shapely.intersects_xy(
                polygon, lon.to_numpy(float), data.latitude.to_numpy(float)
            )
        ]
    unknown = int(data.magnitude.isna().sum())
    data = data.loc[data.magnitude >= site.min_mw].sort_values(
        ["year", "magnitude"], ascending=False
    )
    depth = data.depth[data.depth.between(0, 700)]
    open_years = [
        y
        for y in range(max(site.start_year, 2026), site.end_year + 1)
        if y not in seals
    ]
    observed_from = min(
        getattr(site, "year", today().year), max(seals, default=2025) + 1
    )
    stats = dict(
        area_type="polygon" if polygon is not None else "circle",
        observed_from=observed_from,
        count=len(data),
        maximum=round(float(data.magnitude.max()), 3) if len(data) else None,
        mean_depth=round(float(depth.mean()), 2) if len(depth) else None,
        unknown_mw=unknown,
        excluded_depths=len(data) - len(depth),
        m6_count=int((data.magnitude >= 6).sum()),
        new_m6_count=int(((data.year >= observed_from) & (data.magnitude >= 6)).sum()),
        open_years=open_years,
        revision=rev,
        latest_global_event=last,
    )
    return data, stats


def chart(title, labels, values, xlabel, ylabel, colors):
    return {
        "data": [
            dict(
                type="bar",
                x=labels,
                y=values,
                marker=dict(color=colors),
                name=ylabel,
                hovertemplate="%{x} · %{y}<extra></extra>",
            )
        ],
        "layout": dict(
            title=dict(text=title),
            showlegend=False,
            font=dict(family="Arial", color="#17344a"),
            xaxis=dict(type="category", title=dict(text=xlabel)),
            yaxis=dict(rangemode="tozero", title=dict(text=ylabel)),
            plot_bgcolor="#ffffff",
            margin=dict(l=56, r=18, t=60, b=62),
        ),
    }


def charts(site, data, stats, forecast=None):
    years = list(range(site.start_year, site.end_year + 1))
    counts = data.groupby("year").size().reindex(years, fill_value=0).tolist()
    labels = [str(y) + ("*" if y in stats["open_years"] else "") for y in years]
    colors = ["#c46828" if y in stats["open_years"] else "#087d79" for y in years]
    result = {
        "annual": chart(
            "События по годам",
            labels,
            counts,
            "Год (* — открытый каталог)",
            "События",
            colors,
        )
    }
    for key, field, edges, title, axis, color in [
        (
            "magnitude",
            "magnitude",
            [4, 4.5, 5, 5.5, 6, 6.5, 7, 8, 10],
            "Распределение магнитуд",
            "Магнитуда Mw",
            "#32639e",
        ),
        (
            "depth",
            "depth",
            [0, 10, 30, 70, 150, 300, 500, 700],
            "Распределение глубин",
            "Глубина, км",
            "#087d79",
        ),
    ]:
        bins = np.histogram(data[field].dropna(), bins=edges)[0].tolist()
        labels = [f"{left}–{right}" for left, right in zip(edges, edges[1:])]
        result[key] = chart(title, labels, bins, axis, "События", [color] * len(bins))
    if forecast:
        vals = forecast["values"]
        probs = [
            round(100 * vals["p_" + k], 4) for k in ("m45", "m50", "m52", "m6", "m7")
        ]
        result["probability"] = chart(
            f"Годовая вероятность в ячейке H3 · {vals['year']}",
            ["4,5", "5,0", "5,2", "6,0", "7,0"],
            probs,
            "Порог Mw ≥",
            "Вероятность, %",
            ["#32639e"] * 5,
        )
    return result


def to_geojson(data, limit, offset):
    features = []
    for row in json.loads(data.iloc[offset : offset + limit].to_json(orient="records")):
        point = [row.pop("longitude"), row.pop("latitude")]
        features.append(
            dict(
                type="Feature",
                geometry=dict(type="Point", coordinates=point),
                properties=row,
            )
        )
    return dict(
        type="FeatureCollection", total=len(data), offset=offset, features=features
    )


def strongest(data):
    """Пять наиболее сильных событий за указанный период в выбранном районе."""
    fields = ["year", "magnitude", "depth", "distance_km", "latitude", "longitude"]
    rows = data.nlargest(5, "magnitude")[fields].copy()
    rows.loc[~rows.depth.between(0, 700), "depth"] = np.nan
    return json.loads(rows.to_json(orient="records"))
