"""Повторение каталожных событий, Kanno et al. (2006), уравнения 5, 6, 8, 9.
Таблицы 3–4 и поправка Vs30 с точностью коэффициентов OpenQuake 3.23.
Область применения и источники приведены в IMPACT.md.
"""

from math import hypot, log10, isfinite
from . import analysis
from .sources import today

METHOD = "Kanno 2006 / GeoSystem 1"
# a, b, c, d, стандартное отклонение log10. Ключи SA задают период в секундах.
SHALLOW = {
    "pga": (0.556, -0.003070, 0.256, 0.00547, 0.366),
    "sa02": (0.535, -0.003390, 0.761, 0.00525, 0.401),
    "sa1": (0.710, -0.000878, -1.040, 0.00208, 0.406),
}
DEEP = {
    "pga": (0.409, -0.00389, 1.56, 0, 0.397),
    "sa02": (0.401, -0.00422, 2.02, 0, 0.438),
    "sa1": (0.574, -0.00223, 0.0794, 0, 0.405),
}
SITE = {"pga": (-0.5514, 1.3490), "sa02": (-0.6831, 1.6470), "sa1": (-0.9264, 2.3220)}
LIMITS = "Оценка на поверхности при повторении события. Метод разработан преимущественно по записям Японии. Для других регионов нужна местная проверка. Значения не заменяют нормативный спектр и расчёт нагрузок."
WINDOW = "Рассмотрены события Mw 5,5–7,5 с известной глубиной до 150 км и расстоянием до очага 5–200 км. Крупные разрывы требуют отдельного расчёта."


def reference(project, selection, stats):
    """Фильтры дашборда не управляют исходными данными для правил."""
    # При открытии одного архива в следующем году сохраняем то же окно.
    latest = stats.get("latest_global_event")
    end = (
        min(today().year, int(latest[:4]))
        if latest
        else int(analysis.history().year.max())
    )
    settings = dict(
        radius_km=200.0, polygon=None, start_year=end - 5, end_year=end, min_mw=4.5
    )
    point = project.model_copy(update=settings)
    if any(getattr(project, k) != v for k, v in settings.items()):
        selection, stats = analysis.query(point)
    return point, selection, stats


def response(mw, depth, distance, vs30):
    """Медианы и 16–84-й процентили в долях g, расстояние до гипоцентра в км."""
    result = {}
    for metric, (a, b, c, d, sigma) in (SHALLOW if depth <= 30 else DEEP).items():
        p, q = SITE[metric]
        base = a * mw + b * distance + c - log10(distance + d * 10 ** (0.5 * mw))
        median = 10 ** (base + p * log10(vs30) + q) / 980.665
        result[metric] = dict(
            median=median, low=median / 10**sigma, high=median * 10**sigma
        )
    return result


def estimate(point, events, stats, ground):
    speed = ground["vs30"]
    base = dict(
        method=METHOD,
        scope="surface_scenario",
        catalog_as_of=stats["latest_global_event"],
        revision=stats["revision"],
        start_year=point.start_year,
        end_year=point.end_year,
        radius_km=point.radius_km,
        min_mw=point.min_mw,
        vs30=speed,
        basis=ground["basis"],
        m6_count=stats["m6_count"],
        max_mw=stats["maximum"],
        events=[],
        qualifying=0,
        omitted=0,
        large=0,
        unresolved=0,
        open_years=stats["open_years"],
        unknown_mw=stats["unknown_mw"],
        limits=LIMITS,
        window=WINDOW,
        peaks=None,
    )
    rows = []
    for e in events.loc[events.magnitude >= 5.5].itertuples():
        m = float(e.magnitude)
        if m > 7.5:
            base["large"] += 1
            continue
        if not (0 < e.depth <= 150 and 5 <= hypot(e.distance_km, e.depth) <= 200):
            if (
                not (isfinite(e.depth) and 0 < e.depth <= 700)
                or hypot(e.distance_km, e.depth) < 5
            ):
                base["unresolved"] += 1
            base["omitted"] += 1
            continue
        rows.append(e)
    base["qualifying"] = len(rows)
    warning = ""
    if base["large"]:
        warning += f" Для событий Mw > 7,5 ({base['large']}) отдельно учтите геометрию разрыва."
    if base["unresolved"]:
        warning += " Есть события с неопределённой глубиной или слишком близким очагом. Запросите уточнённые параметры источника."
    if speed is None or not 100 <= speed <= 1500:
        return dict(
            **base,
            status="no_speed",
            message="Для оценки сотрясений нужна Vs30 в диапазоне применения прототипа от 100 до 1 500 м/с. Запросите профиль скоростей из изысканий."
            + warning,
        )
    if not rows:
        return dict(
            **base,
            status="no_events",
            message="В каталоге нет подходящих событий с известной глубиной. Это не означает отсутствия опасности. Запросите местные данные о сотрясениях."
            + warning,
        )
    ranked = []
    for e in rows:
        dist = hypot(e.distance_km, e.depth)
        values = response(e.magnitude, e.depth, dist, speed)
        ranked.append(
            dict(
                year=int(e.year),
                mw=float(e.magnitude),
                depth_km=float(e.depth),
                latitude=float(e.latitude),
                longitude=float(e.longitude),
                source="GEM" if e.source == "gem" else "USGS",
                distance_km=dist,
                epicentral_km=float(e.distance_km),
                values=values,
            )
        )
    ranked.sort(
        key=lambda e: (
            -e["values"]["pga"]["median"],
            e["year"],
            e["latitude"],
            e["longitude"],
        )
    )
    base["events"] = ranked[:3]
    base["peaks"] = {
        key: max(row["values"][key]["median"] for row in ranked) for key in SITE
    }
    first = ranked[0]
    value = f"{base['peaks']['pga']:.4f}".replace(".", ",")
    name = (
        "устья и надшахтных сооружений"
        if point.building_type == "mine"
        else "несущей схемы и креплений оборудования"
    )
    message = f"Для {name} сопоставьте местный расчётный спектр с откликом при повторении события {first['year']} г. У него наибольшая медиана PGA среди рассмотренных событий ({value} g)."
    if ground["basis"] == "grid":
        message += " Уточните Vs30 на месте, поскольку скорость взята по сетке USGS."
    if point.building_type == "mine":
        message += " Подземные выработки и горные удары требуют отдельного анализа."
    return dict(**base, status="available", message=message + warning)


def apply_to_advice(impact, advice):
    """Флаги неполноты и рекомендации сохраняются с результатом СППР."""
    advice["impact_action"] = impact["message"]
    if impact["large"] or impact["unresolved"]:
        text = "Часть сильных событий не вошла в оценку сотрясений."
        if impact["large"]:
            text += f" События Mw > 7,5 ({impact['large']}) требуют модели протяжённого разрыва."
        if impact["unresolved"]:
            text += " Уточните глубину и расстояние до ближайших очагов."
        advice["warnings"].append(dict(text=text, rule_ids=[], source=METHOD))
    elif not impact["events"]:
        advice["limitations"].append(
            dict(text=impact["message"], rule_ids=[], source=METHOD)
        )
