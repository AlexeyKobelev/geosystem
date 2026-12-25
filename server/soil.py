"""Грунты площадки. Выбор источника и подготовка фактов СППР без сетевых вызовов."""

from math import asin, cos, radians, sin, sqrt

DEPTHS = ("0-5", "5-15", "15-30", "30-60", "60-100", "100-200")
FACTORS = {"sand": 10, "silt": 10, "clay": 10, "bdod": 100}
BANDS = {
    "unknown": "Нет оценки",
    "low": "Менее 180 м/с",
    "middle": "От 180 до 360 м/с, не включая 360",
    "upper": "От 360 м/с",
}
BASIS = {
    "survey": "Ввод из отчёта об изысканиях",
    "grid": "По карте USGS",
    "none": "Нет применимого значения",
}
STATES = {
    "regional": "Оценка окрестностей",
    "local": "Сохранённые данные",
    "updated": "Получено из сети",
    "cached": "Из кеша",
    "unavailable": "Источник недоступен",
    "outside": "Нет локального покрытия",
    "no_data": "Нет значения в точке",
    "stale": "Кеш устарел",
    "fallback": "Сохранённые данные при сбое сети",
}


def distance(lat, lon, y, x):
    a = (
        sin(radians(y - lat) / 2) ** 2
        + cos(radians(lat)) * cos(radians(y)) * sin(radians(x - lon) / 2) ** 2
    )
    return 12742 * asin(sqrt(min(1, max(a, 0))))


def band(v):
    if v is None:
        return "unknown"
    if v < 180:
        return "low"
    return "middle" if v < 360 else "upper"


def describe(site, sources):
    """Измерение из отчёта всегда приоритетнее модельного узла."""
    failed = {"status": "unavailable", "data": None}
    usgs = sources.get("usgs", failed)
    isric = sources.get("isric", failed)
    for item in (usgs, isric):
        item["label"] = STATES[item["status"]]
    grid = usgs.get("data") or {}
    profile = (isric.get("data") or {}).get("profile", [])
    # Неподтверждённый или архивный результат не участвует в отборе.
    value = grid.get("vs30") if usgs["status"] != "stale" else None
    basis = "grid" if value is not None else "none"
    manual = getattr(site, "survey_vs30", None)
    if manual is not None:
        value, basis = manual, "survey"
    interval = band(value)
    texture = "unknown"
    if (
        profile
        and isric["status"] not in ("stale", "regional")
        and isric["data"].get("scope") != "regional"
    ):
        bottom = next((p for p in profile if p["depth_cm"] == "100-200"), None)
        if bottom and bottom["sand"] is not None:
            texture = "sand" if bottom["sand"] > 50 else "other"
    return dict(
        latitude=site.latitude,
        longitude=site.longitude,
        vs30=value,
        basis=basis,
        basis_label=BASIS[basis],
        band=interval,
        band_label=BANDS[interval],
        texture=texture,
        survey_ref=getattr(site, "survey_ref", None),
        usgs=usgs,
        isric=isric,
        warning="Состав поверхностных слоёв не характеризует массив на глубине выработок."
        if getattr(site, "building_type", None) == "mine"
        else "Для выбора фундамента проверьте свойства грунта на глубине заложения по результатам изысканий.",
    )
