"""Подготовить локальные картографические слои из открытых данных."""

import json
import sys
from pathlib import Path

import shapely
from shapely.geometry import mapping, shape


def dump(file, data):
    Path(file).write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


def features(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))["features"]


if __name__ == "__main__":
    steps, countries, cities = sys.argv[1:]
    keys = "SEQNUM STARTLONG STARTLAT FINALLONG FINALLAT PLATEBOUND VELOCITYLE VELOCITYDI VELOCITYRI STEPCLASS".split()
    unique = {
        f["properties"]["SEQNUM"]: [f["properties"][k] for k in keys]
        for f in features(steps)
    }
    dump("assets/steps.json", list(unique.values()))
    land = []
    for f in features(countries):
        geom = shape(f["geometry"]).simplify(0.055)
        land.append(
            {
                "type": "Feature",
                "properties": {},
                "geometry": mapping(
                    shapely.set_precision(shapely.make_valid(geom), 0.001)
                ),
            }
        )
    dump("web/land.geojson", dict(type="FeatureCollection", features=land))
    names = {
        "Moscow": "Москва",
        "Saint Petersburg": "Санкт-Петербург",
        "Petropavlovsk-Kamchatsky": "Петропавловск-Камчатский",
        "Tokyo": "Токио",
        "Yekaterinburg": "Екатеринбург",
        "Istanbul": "Стамбул",
        "Almaty": "Алматы",
        "San Francisco": "Сан-Франциско",
        "Novosibirsk": "Новосибирск",
        "Vladivostok": "Владивосток",
        "Sochi": "Сочи",
        "Irkutsk": "Иркутск",
        "Sapporo": "Саппоро",
        "Tallinn": "Таллин",
        "Beijing": "Пекин",
        "Seoul": "Сеул",
        "Ankara": "Анкара",
        "Athens": "Афины",
        "Tbilisi": "Тбилиси",
        "Krasnodar": "Краснодар",
        "Khabarovsk": "Хабаровск",
        "Yuzhno-Sakhalinsk": "Южно-Сахалинск",
    }
    rows = []
    for f in features(cities):
        p = f["properties"]
        rows.append(
            [
                names.get(p["name"], p["name"]),
                p["nameascii"],
                p["adm0name"],
                round(p["latitude"], 5),
                round(p["longitude"], 5),
                p["pop_max"],
            ]
        )
    dump("web/cities.json", sorted(rows, key=lambda r: -r[-1]))
