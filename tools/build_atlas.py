"""Сборка обзорного атласа из локальных TIFF SoilGrids, Natural Earth и сеток USGS."""

import hashlib
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageEnhance
from server.soil import DEPTHS, FACTORS
from server.soil_sources import parse_shakemap
from tools.soil_snapshot import save
from server.catalog import ASSETS


def soil(folder):
    hashes = {}
    layers = []
    for depth in DEPTHS:

        def read(k):
            path = folder / f"{k}_{depth}cm_mean_5000.tif"
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            with Image.open(path) as src:
                assert (
                    src.size == (7962, 2902)
                    and tuple(src.tag_v2[33550])[:2] == (5000, 5000)
                    and np.allclose(
                        src.tag_v2[33922][3:5], (-19949750, 8361000), atol=1e-4, rtol=0
                    )
                )
                return np.asarray(src, dtype=np.int32)

        sand, silt, clay, density = map(read, FACTORS)
        total = sand + silt + clay
        ok = (
            (np.abs(total - 1000) <= 5)
            & (sand >= 0)
            & (silt >= 0)
            & (clay >= 0)
            & (density > 0)
            & (density <= 255)
        )

        def aggregate(x):
            return (x * ok).reshape(1451, 2, 3981, 2).sum((1, 3), dtype=np.int32)

        count = aggregate(ok)
        denom = np.maximum(aggregate(total), 1)
        a = np.rint(aggregate(sand) * 100 / denom)
        b = np.minimum(100 - a, np.rint(aggregate(silt) * 100 / denom))
        d = np.rint(aggregate(density) / np.maximum(count, 1))
        print(depth, np.count_nonzero(count), flush=True)
        layers.append(np.stack([a, b, d]).astype(np.uint8))
    np.savez_compressed(ASSETS / "soil_world.npz", values=np.stack(layers))
    (ASSETS / "soil_world.json").write_text(
        json.dumps(
            dict(
                retrieved=datetime.now(timezone.utc).isoformat(),
                source="https://files.isric.org/soilgrids/latest/data_aggregated/5000m/",
                sha256=hashes,
            ),
            indent=2,
        )
    )


def relief(folder):
    Image.MAX_IMAGE_PIXELS = 240000000
    base = Image.open(folder / "NE2_50M_SR_W/NE2_50M_SR_W.tif").convert("RGB")
    mask = (
        Image.open(folder / "landmask.tif")
        .point(lambda n: 255 if n else 0)
        .resize(base.size, Image.Resampling.LANCZOS)
    )
    land = ImageEnhance.Contrast(base).enhance(1.48)
    ocean = Image.new("RGB", base.size, (100, 185, 231))
    ocean.paste(land, (0, 0), mask)
    ocean.save(ASSETS / "relief.jpg", quality=89, optimize=True)
    segments = []
    for f in json.loads((folder / "countries.geojson").read_text(encoding="utf-8"))[
        "features"
    ]:
        g = f["geometry"]
        for poly in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]:
            for ring in poly:
                line = np.array(ring, dtype=np.float32)
                segments.append(np.stack((line[:-1], line[1:]), axis=1))
    np.savez_compressed(ASSETS / "shores.npz", segments=np.concatenate(segments))
    names = []
    for row in json.loads((folder / "places.geojson").read_text())["features"]:
        p = row["properties"]
        x, y = row["geometry"]["coordinates"][:2]
        names.append(
            [
                p["NAME_RU"] or p["NAME_EN"] or p["NAME"],
                p["NAME_EN"] or p["NAME"],
                p["ADM0NAME"],
                round(y, 5),
                round(x, 5),
                p["POP_MAX"] or 0,
            ]
        )
    Path("web/places.json").write_text(
        json.dumps(
            sorted(names, key=lambda p: -p[-1]),
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )


def japan(folder):
    for path in sorted(folder.glob("us*.xml")):
        url = json.loads(path.with_suffix(".json").read_text())["properties"][
            "products"
        ]["shakemap"][0]["contents"]["download/grid.xml"]["url"]
        print(path.name, flush=True)
        save(ASSETS, "jp_" + path.stem, parse_shakemap(path.read_bytes(), url))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    for name in sys.argv[2:] or ["soil", "relief", "japan"]:
        {"soil": soil, "relief": relief, "japan": japan}[name](folder)
