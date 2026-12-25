"""Внешний REST API. В этом процессе нет десериализации моделей."""

import csv
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import (
    analysis,
    basemap,
    comparison,
    shaking,
    catalog,
    hazard,
    hazard_image,
    reports,
    rules,
    soil,
    tectonics,
)
from .contracts import (
    Address,
    Area,
    Assessment,
    Comparison,
    DrawnArea,
    Forecast,
    Selection,
    SoilRequest,
    Sync,
    TectonicRequest,
)
from .sources import LIMIT

WORKER = os.getenv("WORKER_URL", "http://127.0.0.1:8001")
COLLECTOR = os.getenv("COLLECTOR_URL", "http://127.0.0.1:8002")
KEY = os.getenv("ADMIN_KEY", "")
log = logging.getLogger("uvicorn.error")
spec = rules.load_rules()


def worker(path, payload=None):
    try:
        res = app.state.client.request(
            "POST" if payload is not None else "GET", path, json=payload
        )
        if res.status_code == 409:
            raise HTTPException(409, res.json()["detail"])
        res.raise_for_status()
        return res.json()
    except (httpx.HTTPError, ValueError) as ex:
        raise HTTPException(503, "Сервис прогноза временно недоступен") from ex


def collect(path, body=None, raw=None):
    try:
        if raw is not None:
            res = app.state.collector.post(path, content=raw)
        elif body is None:
            res = app.state.collector.get(path, timeout=3)
        else:
            res = app.state.collector.post(
                path, json=body, timeout={"/sync": 150, "/soil": 27}.get(path, 18)
            )
        if res.status_code in (400, 409, 413, 415, 422, 502):
            raise HTTPException(res.status_code, res.json()["detail"])
        res.raise_for_status()
        return res.json()
    except (httpx.HTTPError, ValueError) as err:
        raise HTTPException(
            503, "Сборщик данных недоступен. Проверьте data-collector."
        ) from err


def soil_info(site):
    body = site.model_dump(include={"latitude", "longitude", "include_soil"})
    try:
        sources = collect("/soil", body)
    except HTTPException as error:
        log.warning("Сведения о грунтах недоступны (%s)", error.status_code)
        sources = {}
    return soil.describe(site, sources)


def plate_info(site):
    result = tectonics.describe(site)
    if site.include_itrf:
        try:
            result.update(
                collect("/motion", site.model_dump(include={"latitude", "longitude"}))
            )
            result["sources"].append("EarthScope · ITRF2020 NNR")
        except HTTPException as e:
            result.update(itrf_status="unavailable", warning=e.detail)
    return result


@asynccontextmanager
async def lifespan(app):
    catalog.init()
    analysis.history()
    tectonics.layers()
    with (
        httpx.Client(
            base_url=WORKER, timeout=httpx.Timeout(90, connect=3), trust_env=False
        ) as client,
        httpx.Client(
            base_url=COLLECTOR, timeout=httpx.Timeout(90, connect=3), trust_env=False
        ) as collector,
    ):
        app.state.client = client
        app.state.collector = collector
        yield


app = FastAPI(
    title="GeoSystem · Сейсмическая аналитика",
    version="2.14.1",
    lifespan=lifespan,
    description="Учебная СППР. Календарные вероятности для ячеек H3, оценка площадки, задания на изыскания и проектирование.",
)
app.mount("/web", StaticFiles(directory=catalog.ROOT / "web"), name="web")
origins = os.getenv(
    "FRONTEND_ORIGINS",
    ",".join(
        f"http://{host}:{port}"
        for host in ["localhost", "127.0.0.1"]
        for port in [8000, 5173, 3000, 8080]
    ),
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins.split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Admin-Key"],
)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or request.headers.get("transfer-encoding"):
            return JSONResponse({"detail": "Нужен Content-Length"}, 411)
        if int(size) > (
            LIMIT + 65536 if request.url.path == "/v1/events/upload" else 65536
        ):
            return JSONResponse({"detail": "Превышен допустимый размер запроса"}, 413)
        origin = request.headers.get("origin")
        if (
            origin
            and origin not in origins.split(",")
            and origin != str(request.base_url).rstrip("/")
        ):
            return JSONResponse({"detail": "Источник запроса не разрешён"}, 403)
    response = await call_next(request)
    path = request.url.path
    if path == "/" or (
        path.startswith("/web/") and path.endswith((".html", ".js", ".css"))
    ):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


@app.exception_handler(RequestValidationError)
async def validation(request, exc):
    issues = []
    for e in exc.errors():
        msg = (
            str(e.get("ctx", {}).get("error", ""))
            or "Проверьте тип, диапазон и обязательные поля"
        )
        issues.append(dict(field=".".join(map(str, e["loc"])), message=msg))
    return JSONResponse({"detail": issues}, 422)


def admin(x_admin_key: Annotated[str | None, Header()] = None):
    if KEY and not secrets.compare_digest((x_admin_key or "").encode(), KEY.encode()):
        raise HTTPException(403, "Для обновления каталога нужен ключ администратора")


@app.get("/", include_in_schema=False)
def root():
    return FileResponse(catalog.ROOT / "web" / "index.html", media_type="text/html")


@app.get(
    "/v1/relief/{z}/{x}/{y}.jpg",
    tags=["Карта"],
    summary="Локальный тайл рельефа Natural Earth",
    response_class=Response,
)
def map_relief(z: int, x: int, y: int):
    if not (0 <= z <= 10 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "За пределами карты")
    return Response(
        basemap.tile(z, x, y),
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/health/live", tags=["Состояние"], summary="Проверить API")
def live():
    return {"alive": True}


@app.get("/health/ready", tags=["Состояние"], summary="Проверить модели и базу")
def ready():
    info = worker("/ready")
    info["collector"] = collect("/ready")
    with catalog.connection() as db:
        info["catalog_revision"] = catalog.revision(db)
    return info


@app.get("/v1/collector", tags=["Состояние"], summary="Состояние сборщика")
def collector_status():
    return collect("/ready")


@app.post("/v1/geocode", tags=["Карта"], summary="Найти адрес по запросу пользователя")
def geocode(body: Address):
    return collect("/geocode", body.model_dump())


@app.post("/v1/tectonics", tags=["Карта"], summary="Движение плит и ближайшая граница")
def plates(body: TectonicRequest):
    result = plate_info(body)
    result["vectors"] = tectonics.vectors(body, body.rings)
    return result


@app.post("/v1/soil", tags=["Карта"], summary="Грунты площадки по координатам")
def soil_at(body: SoilRequest):
    return soil_info(body)


@app.get("/v1/rules", tags=["СППР"], summary="Получить версию и условия правил")
def rulebook():
    return spec


@app.get(
    "/v1/models", tags=["Модели"], summary="Получить параметры и метрики из пакета v4"
)
def models():
    def read(name):
        with (catalog.ROOT / "model" / name).open(encoding="utf-8") as f:
            return [
                {
                    k: (
                        None
                        if v == ""
                        else v
                        if k in ["target", "scenario", "split", "model"]
                        else float(v)
                    )
                    for k, v in row.items()
                }
                for row in csv.DictReader(f)
            ]

    return dict(
        model=worker("/ready"),
        classification=read("selected_class_metrics.csv"),
        regression=read("selected_reg_metrics.csv"),
        periods={"test": [2021, 2024], "external": [2025, 2025]},
    )


@app.post(
    "/v1/predict", tags=["Модели"], summary="Рассчитать годовую оценку для ячейки H3"
)
def predict(request: Forecast):
    return worker("/predict", request.model_dump())


@app.post(
    "/v1/map", tags=["Модели"], summary="Получить GeoJSON с вероятностями по ячейкам H3"
)
def grid(request: Area):
    return worker("/map", request.model_dump())


@app.post(
    "/v1/events/sync",
    tags=["Каталог"],
    summary="Обновить USGS или ленту EMSC",
    dependencies=[Depends(admin)],
)
def sync(request: Sync):
    return collect("/sync", request.model_dump(exclude_unset=True))


@app.post(
    "/v1/events/upload",
    tags=["Каталог"],
    summary="Загрузить CSV либо GeoJSON USGS",
    dependencies=[Depends(admin)],
)
def upload(file: UploadFile):
    fmt = (file.filename or "").split(".")[-1].lower()
    if fmt not in ["csv", "geojson", "json"]:
        raise HTTPException(415, "Поддерживаются CSV и GeoJSON")
    raw = file.file.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise HTTPException(413, "Максимум 16 МиБ")
    return collect("/upload?fmt=" + fmt, raw=raw)


@app.get("/v1/events/imports", tags=["Каталог"], summary="Посмотреть журнал и срезы")
def imports(limit: int = Query(20, ge=1, le=100)):
    with catalog.connection() as db:
        return dict(
            snapshot=catalog.SNAPSHOT,
            closed=[dict(r) for r in db.execute("SELECT * FROM closed")],
            imports=[
                dict(r)
                for r in db.execute(
                    "SELECT * FROM imports ORDER BY revision DESC LIMIT ?", (limit,)
                )
            ],
        )


@app.get(
    "/v1/events",
    tags=["Каталог"],
    summary="Прочитать ленту выбранного источника с 2026 года",
)
def events(
    source: Literal["usgs", "emsc"] = "usgs",
    limit: int = Query(100, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    min_mag: float = Query(0, ge=-5, le=10),
):
    with catalog.connection() as db:
        rows = db.execute(
            "SELECT * FROM events WHERE source=? AND mag>=? ORDER BY time DESC,id LIMIT ? OFFSET ?",
            (source, min_mag, limit, offset),
        )
        return [dict(r) for r in rows]


@app.post(
    "/v1/analytics", tags=["Аналитика"], summary="Получить сводку и три фигуры Plotly"
)
def analytics(filters: Selection):
    data, stats = analysis.query(filters)
    return dict(stats=stats, charts=analysis.charts(filters, data, stats))


@app.post(
    "/v1/epicenters",
    tags=["Аналитика"],
    summary="Получить слой эпицентров по радиусу в GeoJSON",
)
def epicenters(
    filters: Selection,
    limit: int = Query(1000, ge=1, le=5000),
    offset: int = Query(0, ge=0),
):
    data, stats = analysis.query(filters)
    return analysis.to_geojson(data, limit, offset)


@app.post(
    "/v1/assessments",
    status_code=201,
    tags=["СППР"],
    summary="Сформировать и сохранить оценку площадки",
)
def assess(project: Assessment):
    data, stats = analysis.query(project)
    reason = None
    note = None
    site = project.model_dump(mode="json")
    predictions = None
    try:
        forecast = worker(
            "/assessment",
            project.model_dump(
                include={"latitude", "longitude", "year", "polygon", "radius_km"}
            ),
        )
        predictions = forecast.pop("map_values", None)
    except HTTPException as e:
        if e.status_code not in (409, 503):
            raise
        forecast = None
        reason = "unsupported_period" if e.status_code == 409 else "model_missing"
        note = e.detail
    ground = soil_info(project)
    point, events, point_stats = shaking.reference(project, data, stats)
    if stats["revision"] != point_stats["revision"]:
        raise HTTPException(409, "Каталог изменился во время оценки. Повторите расчёт.")
    impact = shaking.estimate(point, events, point_stats, ground)
    decision = rules.decide(spec, point, point_stats, forecast, reason, ground)
    shaking.apply_to_advice(impact, decision["advice"])
    if "forecast" in decision["suppress"]:
        forecast = None
        note = (
            note
            or "Для прогноза землетрясений магнитудой от 6 не хватает данных по этой территории."
        )
    key = uuid4().hex
    path = f"/v1/assessments/{key}"
    summary = None
    if forecast and predictions:
        layer = hazard.snapshot(site, predictions, forecast)
        image_bytes = hazard_image.render(layer, site)
        snapshot = json.dumps(layer, allow_nan=False, separators=(",", ":"))
        summary = {
            k: layer[k]
            for k in (
                "cell_id",
                "year",
                "mw",
                "resolution",
                "intersecting",
                "valid",
                "missing",
                "minimum",
                "maximum",
            )
        }
        summary.update(
            image_url=path + "/hazard-map.png", data_url=path + "/hazard-map.json"
        )
    result = dict(
        id=key,
        created=catalog.stamp(catalog.utcnow()),
        project=site,
        hazard_map=summary,
        impact=impact,
        soil=ground,
        tectonics=plate_info(project),
        stats=stats,
        decision=decision,
        forecast=forecast,
        limitation=note,
        charts=analysis.charts(project, data, stats, forecast),
        strongest=analysis.strongest(data),
        report_url=path + "/report.pdf",
        warning="Учебная предварительная оценка. Не заменяет инженерные изыскания и заключение о безопасности.",
    )
    with catalog.connection(True) as db:
        db.execute(
            "INSERT INTO assessments VALUES(?,?,?)",
            (
                key,
                result["created"],
                json.dumps(result, ensure_ascii=False, allow_nan=False),
            ),
        )
        if summary:
            db.execute(
                "INSERT INTO hazard_maps(assessment_id, png, snapshot) VALUES(?,?,?)",
                (key, image_bytes, snapshot),
            )
    return result


@app.get("/v1/assessments", tags=["СППР"], summary="Просмотреть историю оценок")
def recent(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    with catalog.connection() as db:
        items = db.execute(
            "SELECT result FROM assessments ORDER BY created DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return [
            dict(
                id=d["id"],
                created=d["created"],
                name=d["project"]["name"],
                status=d["decision"]["status"],
                recommendation=d["decision"]
                .get("advice", {})
                .get("recommendation", d["decision"]["message"]),
                report_url=d["report_url"],
            )
            for d in (json.loads(item[0]) for item in items)
        ]


@app.get("/v1/assessments/{key}", tags=["СППР"], summary="Получить сохранённую оценку")
def get_assessment(key: str):
    with catalog.connection() as db:
        row = db.execute("SELECT result FROM assessments WHERE id=?", (key,)).fetchone()
        if row is None:
            raise HTTPException(404, "Оценка не найдена")
        return json.loads(row[0])


def saved_map(key: str, *, data=False):
    query = (
        "SELECT snapshot FROM hazard_maps WHERE assessment_id=?"
        if data
        else "SELECT png FROM hazard_maps WHERE assessment_id=?"
    )
    with catalog.connection() as db:
        row = db.execute(query, (key,)).fetchone()
    if row is None:
        raise HTTPException(404, "Для этой оценки нет сохранённой карты опасности")
    return row[0]


@app.get(
    "/v1/assessments/{key}/hazard-map.png",
    tags=["Экспорт"],
    summary="Скачать карту сейсмической опасности",
    response_class=Response,
)
def map_image(key: str):
    return Response(
        saved_map(key),
        media_type="image/png",
        headers={"Content-Disposition": f'inline; filename="GeoSystem_{key}_map.png"'},
    )


@app.get(
    "/v1/assessments/{key}/hazard-map.json",
    tags=["Карта"],
    summary="Получить сохранённые значения и контуры ячеек карты",
)
def map_snapshot(key: str):
    layer = json.loads(saved_map(key, data=True))
    return hazard.interactive(layer)


@app.get(
    "/v1/assessments/{key}/report.pdf",
    tags=["Экспорт"],
    summary="Скачать отчёт PDF",
    response_class=Response,
)
def report(key: str):
    result = get_assessment(key)
    content = reports.pdf(result, saved_map(key) if result.get("hazard_map") else None)
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="GeoSystem_{key}.pdf"'},
    )


@app.get(
    "/v1/assessments/{key}/charts/{name}.png",
    tags=["Экспорт"],
    summary="Получить график PNG",
    response_class=Response,
)
def image(key: str, name: Literal["annual", "depth", "magnitude", "probability"]):
    chart = get_assessment(key)["charts"].get(name)
    if not chart:
        raise HTTPException(404, "Данных для этого графика нет")
    return Response(reports.png(chart), media_type="image/png")


@app.post(
    "/v1/region-point",
    tags=["Карта"],
    summary="Проверить контур и выбрать точку внутри",
)
def region_point(body: DrawnArea):
    try:
        return body.choose()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post(
    "/v1/comparisons",
    tags=["СППР"],
    summary="Сопоставить от двух до пяти сохранённых площадок",
)
def compare_sites(selection: Comparison):
    try:
        return comparison.compare([get_assessment(key) for key in selection.ids])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post(
    "/v1/comparisons/report.pdf",
    tags=["Экспорт"],
    summary="Сравнительный отчёт PDF",
    response_class=Response,
)
def compare_report(selection: Comparison):
    data = compare_sites(selection)
    return Response(
        reports.compare_pdf(data),
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="GeoSystem_Comparison.pdf"'
        },
    )
