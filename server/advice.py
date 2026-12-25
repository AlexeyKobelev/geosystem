"""Объединение выводов базы знаний. Работает только с фактами сохранённого расчёта."""

from datetime import date

from .construction import prepare_brief

FORECAST_GAPS = {
    "unsupported_period": (
        "На {year} год прогноз пока недоступен.",
        "Уточнить доступный год прогноза и запросить оценку на этот период",
    ),
    "model_missing": (
        "Не удалось получить прогноз на {year} год.",
        "Повторить запрос прогноза за тот же год после восстановления связи",
    ),
    "insufficient_data": (
        "Сведений о землетрясениях магнитудой от 6 недостаточно для прогноза.",
        "Уточнить у сейсмолога период надёжной регистрации землетрясений и запросить местные данные",
    ),
}
ZONING = {
    "missing": "Заключение по районированию не указано.",
    "incompatible": "Указанная карта неприменима к участку.",
    "unclassified": "Карта указана без вывода о категории проверки.",
    "standard_review": "По введённым сведениям предусмотрена обычная проверка.",
    "enhanced_review": "По введённым сведениям нужна дополнительная проверка.",
}


def number(value, digits=2):
    if value is None:
        return "—"
    return f"{value:.{digits}f}".rstrip("0").rstrip(".").replace(".", ",")


def percent(p):
    if p is None:
        return "—"
    if 0 < p < 0.0001:
        return "менее 0,01 %"
    return number(p * 100) + " %"


def readable_date(value: date):
    return value.strftime("%d.%m.%Y")


def group_rows(rows, matched, values):
    """Каждая группа формирует один вывод со всеми его основаниями."""
    for row in rows:
        if not matched.intersection(row["any"]) or matched.intersection(
            row.get("unless", [])
        ):
            continue
        ids = sorted(matched.intersection(row["any"] + row.get("include", [])))
        yield dict(text=row["text"].format_map(values), rule_ids=ids)


def synthesize(policy, decision, project, stats, forecast, ground):
    f = decision["facts"]
    ids = {h["rule_id"] for h in decision["hits"]}
    stage_id = next(i for i in policy["stages"] if i in ids)
    stage = policy["stages"][stage_id]
    # После запрета на публикацию прогноза его численные значения здесь не используются.
    v = forecast["values"] if f["forecast_state"] == "available" else {}
    gap, action = FORECAST_GAPS.get(f["forecast_state"], ("", ""))
    grid = ground["usgs"]["data"] or {}
    soil = ground["isric"]["data"] or {}
    bottom = next(
        (r for r in soil.get("profile", []) if r["depth_cm"] == "100-200"), {}
    )
    context = dict(
        year=project.year,
        probability=percent(v.get("p_m6")),
        observed_from=max(stats["observed_from"], project.start_year),
        observed_mw=number(max(6, project.min_mw), 3),
        observed=stats["new_m6_count"],
        vs30=number(ground["vs30"]),
        offset=number(grid.get("offset_km")),
        sand=number(bottom.get("sand")),
        period=f"{project.start_year}–{project.end_year} гг.",
        zoning_gap=ZONING[project.zoning_review],
        forecast_gap=gap.format(year=project.year),
        forecast_action=action,
        maximum=number(stats["maximum"], 3),
        start=readable_date(project.start_date) if project.start_date else "",
        handover=readable_date(project.handover_date) if project.handover_date else "",
    )
    result = {
        name: list(group_rows(policy[name], ids, context))
        for name in ("limitations", "warnings")
    }
    if soil.get("scope") == "regional" and project.site_soil == "missing":
        result["limitations"].append(
            dict(
                text=f"Сведения о составе почвы относятся к окрестностям в {number(soil['offset_km'])} км от участка. Для расчёта фундамента нужен разрез грунтов под зданием.",
                rule_ids=[],
                source="SoilGrids",
            )
        )

    result["tasks"] = []
    result["warnings"] = [
        w for w in result["warnings"] if not set(w["rule_ids"]) & {"R04", "R16", "R26"}
    ]
    if project.building_type == "mine":
        result["limitations"] = [
            w
            for w in result["limitations"]
            if "source" not in w and not set(w["rule_ids"]) & {"R05", "R33"}
        ]
        for w in result["warnings"]:
            w["text"] = (
                w["text"]
                .replace("на здание", "на поверхности")
                .replace("колебания здания", "колебания поверхности")
            )
    prepare_brief(policy, decision, project, ground, result, stats, context)
    return dict(
        **result,
        stage=stage["title"],
        checkpoint="Повторите оценку при изменении границ выработок или получении новых данных о массиве."
        if project.building_type == "mine"
        else stage["checkpoint"].format_map(context),
        stage_rule_id=stage_id,
        zoning_note=None,
        scope="СППР не выдаёт разрешение на строительство. Состав изысканий и расчётов уточните по местным нормам. Приведены только дополнительные меры. Обязательные требования действуют при любой оценке.",
    )
