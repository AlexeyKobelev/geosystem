"""Единственное приложение, которое обращается к внешним источникам данных."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from typing import Literal

from fastapi import FastAPI, HTTPException, Request

from . import catalog, geosources, soil_sources
from .catalog import connection, ingest
from .contracts import Address, Site, SoilRequest, Sync
from .sources import LIMIT, SourceError, emsc, month_range, today, usgs

log = logging.getLogger("uvicorn.error")
MINUTES = int(os.getenv("SYNC_MINUTES", "60"))


def synchronize(source, days=7, month=None):
    if source == "emsc":
        raw = emsc()
        return (
            ingest(raw, "geojson", source, "emsc-latest")
            if raw
            else {"changed": 0, "source": source}
        )
    if month:
        start, stop = month_range(*map(int, month.split("-")))
        if start > today():
            raise ValueError("Месяц ещё не наступил")
    else:
        stop = today() + timedelta(days=1)
        with connection() as db:
            closed = db.execute(
                "SELECT coalesce(max(year),2025) FROM closed"
            ).fetchone()[0]
        start = max(
            stop - timedelta(days=days), stop.replace(year=closed + 1, month=1, day=1)
        )
    stop = min(stop, today() + timedelta(days=1))
    raw = usgs(start, stop)
    if not raw:
        return {"changed": 0, "source": source}
    return ingest(raw, "csv", source, f"fdsn {start}..{stop}")


async def refresh():
    while True:
        for provider in ("usgs", "emsc"):
            try:
                result = await asyncio.to_thread(synchronize, provider)
                log.info("Синхронизация %s. Изменено %s", provider, result["changed"])
            except Exception:
                log.exception("Синхронизация %s не выполнена", provider)
        await asyncio.sleep(MINUTES * 60)


@asynccontextmanager
async def lifespan(app):
    catalog.init()
    task = asyncio.create_task(refresh()) if MINUTES > 0 else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    title="GeoSystem · Сбор данных", lifespan=lifespan, docs_url=None, redoc_url=None
)


@app.get("/ready")
def ready():
    with connection() as db:
        return dict(
            service="data-collector",
            ready=True,
            revision=catalog.revision(db),
            sync_minutes=MINUTES,
        )


@app.post("/sync")
def sync(body: Sync):
    try:
        return synchronize(**body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except SourceError as e:
        raise HTTPException(502, str(e)) from e


@app.post("/upload")
async def upload(request: Request, fmt: Literal["csv", "json", "geojson"]):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > LIMIT:
            raise HTTPException(413, "Максимум 16 МиБ")
        raw.extend(chunk)
    try:
        return await asyncio.to_thread(ingest, bytes(raw), fmt, "usgs", "file")
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/geocode")
def geocode(body: Address):
    try:
        return geosources.search(body.query)
    except SourceError as e:
        raise HTTPException(502, str(e)) from e


@app.post("/soil")
def soil(body: SoilRequest):
    return soil_sources.collect(body)


@app.post("/motion")
def motion(body: Site):
    try:
        return geosources.motion(body)
    except SourceError as e:
        raise HTTPException(502, str(e)) from e
