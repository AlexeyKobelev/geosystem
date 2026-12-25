"""Внутренний процесс. Загружает только доверенный пакет v4 при старте."""

import hashlib
import json
from contextlib import asynccontextmanager
from threading import Lock

import h3
import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException

from . import catalog, hazard
from .contracts import Area, Forecast, ReportArea

MODEL = catalog.ROOT / "model"


def verify():
    for line in (MODEL / "SHA256SUMS.txt").read_text().splitlines():
        expected, name = line.split(maxsplit=1)
        if hashlib.sha256((MODEL / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"Не совпадает SHA-256 файла {name}")


class Engine:
    def __init__(self):
        verify()
        from model import geosystem_inference as ml

        self.ml = ml
        self.bundle = joblib.load(MODEL / "selected_models.joblib")
        self.history = pd.read_parquet(MODEL / "events_history.parquet")
        self.static = pd.read_parquet(MODEL / "grid_static.parquet")
        self.lock = Lock()
        self.cached = None
        base = pd.read_parquet(MODEL / "forecast_features_2026.parquet")
        predicted = ml.predict_seismic(self.bundle, base)
        reference = pd.read_parquet(MODEL / "forecast_2026.parquet")
        pd.testing.assert_frame_equal(
            predicted,
            reference,
            check_dtype=False,
            check_exact=False,
            atol=1e-8,
            rtol=1e-7,
        )
        self.baseline = predicted.set_index("cell_id", drop=False)
        self.info = dict(
            ready=True,
            version="4",
            cells=len(predicted),
            resolution=3,
            preloaded_year=2026,
            classifier=self.bundle["classifier_name"],
            regressors=self.bundle["regressor_names"],
            thresholds=self.bundle["thresholds_by_target"],
            reference_checked=True,
        )

    def frame(self, year):
        if year == 2026:
            return self.baseline, dict(mode="annual", through=2025, version="4")
        with self.lock, catalog.connection() as db:
            closed = db.execute(
                "SELECT coalesce(max(year),2025) FROM closed"
            ).fetchone()[0]
            if year > closed + 1:
                raise HTTPException(
                    409,
                    f"Нет проверенного каталога за {closed + 1} год. Последняя доступная оценка за {closed + 1} год.",
                )
            rev = db.execute(
                "SELECT sha256 FROM closed WHERE year=?", (year - 1,)
            ).fetchone()[0]
            key = (year, rev)
            cached = self.cached
            if cached and cached[0] == key:
                return cached[1:]
            latest = pd.read_sql_query(
                """SELECT cell_id,year,latitude,longitude,depth,mw AS magnitude,time
                FROM events WHERE source='usgs' AND mag>=4 AND year<? ORDER BY year,id""",
                db,
                params=(year,),
            )
            if latest.empty or latest.year.max() != year - 1:
                raise HTTPException(409, "Каталог обновлений за требуемый год пуст")
            events = pd.concat(
                [self.history, latest.drop(columns="time")], ignore_index=True
            )
            meta = dict(
                mode="annual",
                through=year - 1,
                version="4",
                revision=rev,
                latest_event=latest.time.max(),
                added_events=len(latest),
                unresolved_mw=int(latest.magnitude.isna().sum()),
            )
            frame = self.ml.build_forecast_features(
                self.bundle, events, self.static, year, year - 1
            )
            pred = self.ml.predict_seismic(self.bundle, frame).set_index(
                "cell_id", drop=False
            )
            self.cached = (key, pred, meta)
            return pred, meta

    def point(self, site):
        table, meta = self.frame(site.year)
        return self.from_frame(site, table, meta)

    def from_frame(self, site, table, meta):
        cell = h3.latlng_to_cell(site.latitude, site.longitude, 3)
        return dict(
            model=dict(meta, thresholds_m6=self.info["thresholds"]["m6"]),
            values=json.loads(table.loc[cell].to_json(double_precision=15)),
        )


@asynccontextmanager
async def lifespan(app):
    catalog.init()
    app.state.engine = Engine()
    yield


app = FastAPI(
    title="Расчёт GeoSystem", lifespan=lifespan, docs_url=None, redoc_url=None
)


@app.get("/ready")
def ready():
    engine = app.state.engine
    return engine.info


@app.post("/predict")
def predict(request: Forecast):
    return app.state.engine.point(request)


@app.post("/assessment")
def assessment(request: ReportArea):
    """Площадка и её окрестности из одной ревизии расчёта."""
    engine = app.state.engine
    frame, meta = engine.frame(request.year)
    result = engine.from_frame(request, frame, meta)
    if result["values"]["mc_status_m6"] == "estimated_below_threshold":
        result["map_values"] = hazard.neighbors(frame, request.model_dump())
    return result


@app.post("/map")
def area(request: Area):
    frame, meta = app.state.engine.frame(request.year)
    cell = h3.latlng_to_cell(request.latitude, request.longitude, 3)
    key = request.threshold
    features = []
    for index in h3.grid_disk(cell, request.rings):
        row = frame.loc[index]
        boundary = [
            [request.longitude + (lon - request.longitude + 180) % 360 - 180, lat]
            for lat, lon in h3.cell_to_boundary(index)
        ]
        features.append(
            dict(
                type="Feature",
                id=index,
                properties=dict(
                    cell_id=index,
                    year=request.year,
                    threshold=key,
                    probability=float(row["p_" + key]),
                    priority=row["priority_" + key],
                    mc_status=row["mc_status_" + key],
                ),
                geometry=dict(type="Polygon", coordinates=[boundary + [boundary[0]]]),
            )
        )
    return dict(type="FeatureCollection", features=features, model=meta)
