"""Подготовить локальный срез USGS или ISRIC для data-collector."""

import argparse
import hashlib
import json
import os
import time
from io import BytesIO

import httpx
import numpy as np
from PIL import Image

from server import catalog
from server.soil import DEPTHS, FACTORS
from server.soil_sources import parse_shakemap, GRID_URL, MAX_GRID, get

WCS = "https://maps.isric.org/mapserv"
CRS = "http://www.opengis.net/def/crs/EPSG/0/4326"


def wcs_url(prop, depth, bounds):
    w, s, e, n = bounds
    return (
        f"{WCS}?map=/map/{prop}.map&SERVICE=WCS&VERSION=2.0.1&REQUEST=GetCoverage"
        f"&COVERAGEID={prop}_{depth}cm_mean&FORMAT=image/tiff&SUBSETTINGCRS={CRS}"
        f"&SUBSET=Lat({s:.3f},{n:.3f})&SUBSET=Long({w:.3f},{e:.3f})&OUTPUTCRS={CRS}&WIDTH=360&HEIGHT=360"
    )


def wcs(bounds, folder=None):
    w, s, e, n = bounds
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90 and e - w <= 2 and n - s <= 2):
        raise ValueError("Укажите область до 2° по каждой оси")
    arrays = []
    hashes = {}
    for prop in FACTORS:
        for depth in DEPTHS:
            name = prop + depth + ".tif"
            if folder:
                raw = (folder / name).read_bytes()
            else:
                print(name, flush=True)
                time.sleep(1)
                res = httpx.get(wcs_url(prop, depth, bounds), timeout=45)
                res.raise_for_status()
                raw = res.content
            hashes[name] = hashlib.sha256(raw).hexdigest()
            with Image.open(BytesIO(raw)) as im:
                if (
                    im.format != "TIFF"
                    or im.width * im.height > 2000000
                    or im.mode not in ("I", "I;16")
                ):
                    raise ValueError("Неподдерживаемый формат WCS")
                x, y = im.tag_v2[33922][3:5]
                dx, dy = im.tag_v2[33550][:2]
                if not np.allclose(
                    [x, y - im.height * dy, x + im.width * dx, y],
                    bounds,
                    rtol=0,
                    atol=1e-6,
                ):
                    raise ValueError("WCS вернул другую область")
                arrays.append(np.array(im, dtype=np.int16))
    h, width = arrays[0].shape
    grid = np.stack(arrays).reshape(len(FACTORS), len(DEPTHS), h, width)
    meta = dict(
        bounds=bounds,
        product="SoilGrids 2.0 · WCS",
        url=WCS,
        retrieved=catalog.stamp(catalog.utcnow()),
    )
    return dict(values=grid, meta=meta, hashes=json.dumps(hashes))


def save(folder, name, content):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"soil_{name}.npz"
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as target:
        np.savez_compressed(target, **{**content, "meta": json.dumps(content["meta"])})
    os.replace(tmp, path)
    print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--grid-url", help="Ссылка на grid.xml ShakeMap USGS")
    source.add_argument(
        "--bounds", type=float, nargs=4, metavar=("WEST", "SOUTH", "EAST", "NORTH")
    )
    args = parser.parse_args()
    if args.grid_url:
        if not GRID_URL.fullmatch(args.grid_url):
            parser.error("Нужен адрес grid.xml на earthquake.usgs.gov")
        data = get(args.grid_url, limit=MAX_GRID, deadline=time.monotonic() + 80)
        save(catalog.DB.parent, "usgs", parse_shakemap(data, args.grid_url))
    else:
        save(catalog.DB.parent, "isric", wcs([round(x, 3) for x in args.bounds]))


if __name__ == "__main__":
    main()
