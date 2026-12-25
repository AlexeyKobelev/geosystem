"""Проверка локального покрытия в координатах городов Natural Earth."""

import json
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
from server import catalog
from server.contracts import SoilRequest
from server.soil_atlas import regional_profile
from server.soil_sources import local


def main():
    names = json.loads((catalog.ROOT / "web/places.json").read_text(encoding="utf-8"))
    japan = [row for row in names if row[2] == "Japan"]
    misses = []
    profiles = 0
    with (
        TemporaryDirectory() as tmp,
        patch.object(catalog, "DB", Path(tmp) / "empty.db"),
    ):
        for name, _, _, lat, lon, _ in japan:
            point = SoilRequest(latitude=lat, longitude=lon, include_soil=False)
            if not local("usgs", point):
                misses.append((name, lat, lon))
            profile = regional_profile(point)
            if profile:
                profiles += 1
                assert len(profile["profile"]) == 6 and profile["offset_km"] <= 30
    print("Точек справочника в Японии", len(japan))
    print("С оценкой Vs30", len(japan) - len(misses))
    print("С обзорным профилем почвы", profiles)
    for name, lat, lon in misses:
        print("Нет подходящего узла Vs30", name, lat, lon)


if __name__ == "__main__":
    main()
