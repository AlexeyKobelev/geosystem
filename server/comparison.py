"""Сравнение сохранённых расчётов по Парето. Повторных запросов к моделям нет."""

from .shaking import METHOD

METRICS = {
    "p6": "Вероятность Mw ≥ 6",
    "pga": "PGA",
    "sa02": "Sa (0,2 с)",
    "sa1": "Sa (1,0 с)",
}


def show(key, value):
    if value is None:
        return "—"
    if key == "p6":
        return ("<0,01" if 0 < value < 0.0001 else f"{100 * value:.2f}").replace(
            ".", ","
        ) + " %"
    return ("<0,0001" if 0 < value < 0.0001 else f"{value:.4f}").replace(
        ".", ","
    ) + " g"


def site_row(d):
    p = d["project"]
    a = d["decision"]["advice"]
    impact = d["impact"]
    restriction = a.get("restriction")
    v = (d.get("forecast") or {}).get("values", {})
    vals = {
        "p6": v.get("p_m6"),
        **{key: (impact["peaks"] or {}).get(key) for key in ("pga", "sa02", "sa1")},
    }
    flags = {h["rule_id"] for h in d["decision"]["hits"]}
    # При наличии дополнительных инженерных ограничений вариант не вытесняет другой.
    risks = sorted(
        flags
        & {
            "R03",
            "R13",
            "R14",
            "R15",
            "R19",
            "R20",
            "R22",
            "R23",
            "R29",
            "R30",
            "R31",
            "R32",
            "R35",
        }
    )
    return dict(
        period=str(impact["start_year"]) + "–" + str(impact["end_year"]),
        id=d["id"],
        name=p["name"],
        latitude=p["latitude"],
        longitude=p["longitude"],
        cell=v.get("cell_id"),
        title=a["site"]["title"],
        restriction=restriction["title"] if restriction else None,
        report_url=d["report_url"],
        metrics=vals,
        formatted={k: show(k, v) for k, v in vals.items()},
        ground=a["site"]["profile"][2]["value"],
        gaps=d["decision"]["gap_rule_ids"],
        signals=risks,
        vs30=impact["vs30"],
        basis=impact["basis"],
        count=impact["qualifying"] if impact["events"] else 0,
        eligible=impact["qualifying"],
        unresolved=impact.get("unresolved", 0),
        large=impact["large"],
        missing=impact["omitted"],
        m6=impact["m6_count"],
        max_mw=impact["max_mw"],
        kind=p["building_type"],
        year=p["year"],
        as_of=p["as_of"],
        condition=p["ground_condition"],
        action=a["site"]["next"] if not restriction else restriction["action"],
    )


def additional_constraints(a, b):
    # Сигналы одной природы вложены. Недавние толчки включают сам факт
    # наличия сильных событий, более строгая категория включает более мягкую.
    covered = set(b["signals"]) | set(b["gaps"])
    if "R15" in covered:
        covered.add("R32")
    if "R13" in covered:
        covered.add("R14")
    if covered & {"R19", "R20"}:
        covered.add("R23")
    return (set(a["signals"]) | set(a["gaps"])) - covered


def better_metrics(a, b):
    # Различие меньше точности вывода само по себе не даёт предпочтения.
    pairs = [(a["metrics"][k], b["metrics"][k]) for k in METRICS]
    return all(x <= y for x, y in pairs) and any(
        a["formatted"][k] != b["formatted"][k] for k in METRICS
    )


def compare(saved):
    if any((d.get("impact") or {}).get("method") != METHOD for d in saved):
        raise ValueError(
            "В истории есть оценка прежней версии. Пересчитайте её для сравнения сотрясений."
        )
    points = {
        (
            round(d["project"]["latitude"], 6),
            round((d["project"]["longitude"] + 180) % 360, 6),
        )
        for d in saved
    }
    if len(points) != len(saved):
        raise ValueError("Для сравнения нужны разные точки на карте.")
    rows = [site_row(d) for d in saved]
    first = saved[0]["impact"]
    result = dict(
        rows=rows,
        winner=None,
        criteria=METRICS,
        year=rows[0]["year"],
        revision=first["revision"],
        start_year=first["start_year"],
        end_year=first["end_year"],
        radius_km=first["radius_km"],
        note="Для каждого показателя сотрясений взята наибольшая медиана среди подходящих событий около своей точки. Это могут быть разные землетрясения. Медианы не определяют безопасность. Уточните грунты и нормативные воздействия. Метод Kanno разработан преимущественно по записям Японии.",
        reasons=[],
    )

    def stop(message):
        return dict(**result, status="inconclusive", message=message)

    if (
        len({r["kind"] for r in rows}) != 1
        or len({(r["year"], r["as_of"]) for r in rows}) != 1
    ):
        return stop(
            "Выберите один тип объекта, одну дату оценки и один год прогноза для всех вариантов."
        )
    if any(None in r["metrics"].values() for r in rows):
        return stop(
            "У части вариантов нет применимого прогноза или оценки сотрясений. Пропуски не считаются нулём."
        )
    signature = {
        (
            d["decision"]["version"],
            (d.get("forecast") or {}).get("model", {}).get("version"),
            (d.get("forecast") or {}).get("model", {}).get("through"),
            *(
                d["impact"][k]
                for k in ("revision", "start_year", "end_year", "min_mw", "radius_km")
            ),
        )
        for d in saved
    }
    if len(signature) != 1:
        return stop(
            "Различаются версии каталога, прогноза, правил или периоды. Повторите расчёты на одних данных."
        )
    if any(r["restriction"] for r in rows):
        return stop(
            "По проекту есть запрет или невыполненное условие. Разберите ограничение до сравнения."
        )
    if any(r["unresolved"] for r in rows):
        return stop(
            "Есть события без надёжной глубины или с расстоянием до очага менее 5 км. Уточните параметры очагов."
        )
    if (
        len({r["basis"] for r in rows}) > 1
        or len({r["condition"] == "unknown" for r in rows}) > 1
    ):
        return stop(
            "Детальность изысканий или источники Vs30 различаются. Сначала получите сопоставимые данные."
        )
    if any(r["large"] or r["missing"] for r in rows):
        result["note"] += (
            " Есть события вне расчёта. Отдельно оцените их влияние, в том числе по геометрии крупных разрывов."
        )
    if any(r["large"] for r in rows):
        return stop(
            "В радиусе 200 км есть события Mw > 7,5. До выбора площадки уточните влияние крупных разрывов."
        )
    if rows[0]["cell"] and len({r["cell"] for r in rows}) == 1:
        result["note"] = (
            "Все точки попали в одну ячейку прогноза, поэтому годовая вероятность одинакова. "
            + result["note"]
        )
    best = next(
        (
            x
            for x in rows
            if all(x is other or better_metrics(x, other) for other in rows)
        ),
        None,
    )
    if best:
        extra = set().union(*(additional_constraints(best, other) for other in rows))
        if extra:
            index = rows.index(best)
            for hit in saved[index]["decision"]["hits"]:
                if hit["rule_id"] in extra:
                    result["reasons"].append(hit["explanation"])
            return stop(
                f"У варианта № {index + 1} наименьшие или равные значения по всем показателям, но есть дополнительные ограничения. До их уточнения выбор отложен."
            )
    if not best:
        for key, label in METRICS.items():
            ordered = sorted(rows, key=lambda row: row["metrics"][key])
            lo, hi = ordered[0], ordered[-1]
            if lo["formatted"][key] != hi["formatted"][key]:
                result["reasons"].append(
                    f"{label} у № {rows.index(lo) + 1} — {lo['formatted'][key]}, у № {rows.index(hi) + 1} — {hi['formatted'][key]}."
                )
        return stop(
            "Однозначного предпочтения нет. Показатели совпадают, преимущества распределены между точками или различаются ограничения."
        )
    for i, other in enumerate(rows, 1):
        if other is best:
            continue
        differences = [
            f"{label} {best['formatted'][k]} против {other['formatted'][k]}"
            for k, label in METRICS.items()
            if best["formatted"][k] != other["formatted"][k]
        ]
        result["reasons"].append(
            f"По сравнению с № {i} ниже " + ", ".join(differences) + "."
        )
    result["winner"] = best["id"]
    number = rows.index(best) + 1
    return dict(
        **result,
        status="preferred",
        message=f"Для дальнейших изысканий предпочтителен вариант № {number}. У него ниже хотя бы один показатель в каждой паре, остальные не выше. Дополнительных ограничений по имеющимся данным нет.",
    )
