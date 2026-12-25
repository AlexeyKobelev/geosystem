"""Скачать исходный снимок ComCat. Запуск из корня проекта через python -m tools.seed."""

import csv
import gzip
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server.sources import USGS, month_range, today, usgs


def download(m):
    left, right = month_range(2026, m)
    right = min(right, today() + timedelta(days=1))
    raw = usgs(left, right).decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(raw)))
    if not 0 < len(rows) < 20000:
        raise ValueError(f"Проверить выгрузку {left}")
    print(m, len(rows), flush=True)
    return [r for r in rows if left.isoformat() <= r["time"][:10] < right.isoformat()]


if __name__ == "__main__":
    fields = "id time updated latitude longitude depth mag magType type".split()
    with ThreadPoolExecutor(3) as pool:
        events = [
            r
            for group in pool.map(
                download,
                range(1, 13) if today().year > 2026 else range(1, today().month + 1),
            )
            for r in group
        ]
    target = Path("assets/usgs_2026.csv.gz")
    assert len(set(r["id"] for r in events)) == len(events)
    with gzip.open(target, "wt", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(events)
    meta = dict(
        url=USGS,
        downloaded=datetime.now(timezone.utc).isoformat(),
        minmagnitude=4,
        count=len(events),
        first=events[0]["time"],
        last=events[-1]["time"],
        sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
    )
    Path("assets/snapshot.json").write_text(json.dumps(meta, indent=2))
    print(meta)
