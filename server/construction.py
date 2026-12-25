"""Задание на проектирование по фактам площадки. Расчёты выполняют специалисты."""

from .contracts import Assessment

# Пара «что проверить, зачем» для каждого назначения объекта.
ROUTES = {
    "residential": (
        "Проверьте крепления облицовки и козырьков над дверями. Проследите путь от каждой квартиры до места сбора и проверьте аварийное освещение лестниц.",
        "При толчках обломки фасада могут перекрыть выход из дома.",
        "Проверьте крепления стояков и возможность отключить повреждённую секцию. Отметьте на плане запорные устройства водопровода и, если есть газ, газопровода.",
        "Если при толчках разорвётся ввод, без воды может остаться весь дом.",
    ),
    "school": (
        "Проверьте одновременный выход классов, столовой и спортзала. Разведите встречные потоки, определите места сбора и учёта детей.",
        "При массовом выходе упавшие шкафы могут перекрыть узкий коридор.",
        "Проверьте крепление светильников, потолков и труб над проходами. Разместите резервное оповещение и освещение вдоль маршрутов.",
        "Дети должны слышать указания и видеть путь даже при отказе основной сети.",
    ),
    "hospital": (
        "Проверьте маршруты персонала с кроватями и каталками, возможность перемещения в соседние защищённые зоны и доступ скорой помощи.",
        "Часть пациентов не может покинуть этаж самостоятельно. Для переноса нужны свободные проходы и место для разворота.",
        "Разведите основные и резервные линии питания. Проверьте крепления медицинских газов, возможность локального отключения и резерв воды.",
        "Повреждение одного узла не должно прерывать жизнеобеспечение одновременно в нескольких отделениях.",
    ),
    "industrial": (
        "Проложите пути выхода в обход опасных установок и мест возможного разлива. Сверьте выходы со схемой аварийной остановки.",
        "После толчков утечки и падение оборудования могут сделать привычный маршрут непроходимым.",
        "Проверьте анкеровку аппаратов, гибкость подключений и доступ к аварийным отсечным устройствам вне опасных зон.",
        "Смещение оборудования может повредить жёсткие соединения и вызвать утечку при остановке производства.",
    ),
    "other": (
        "Уточните назначение, пиковое число людей и потребность в сопровождении. Проверьте выходы при блокировании основного пути.",
        "Вместимость и подвижность пользователей определяют требования к пропускной способности маршрутов.",
        "Определите критичных потребителей, узлы отключения и резервные трассы. Проверьте доступность после повреждения коридоров.",
        "Совместная прокладка основных и резервных линий создаёт риск их одновременного отказа.",
    ),
}
GROUND = {
    "expansive": (
        "Оцените подъём и усадку основания по испытаниям при замачивании и высыхании. Сравните замену набухающего грунта под плитой и защиту от колебаний влажности по краям основания.",
        "Изменение влажности может вызвать неравномерный подъём опор и трещины в плите.",
    ),
    "competent": (
        "Проверьте плиту или ленту на естественном основании. Если несущая способность и осадки укладываются в расчётные пределы, сравните вариант без свай со свайным.",
        "Если толщина слоя меняется, осадки опор могут различаться. Уточните его толщину и непрерывность под всеми опорами.",
    ),
    "weak": (
        "Сравните усиление основания под плитой и передачу нагрузки сваями на более прочные слои. Рассмотрите буронабивные и забивные сваи.",
        "Осадка слабого слоя может вызвать перекос и дополнительные усилия в сваях. Сравните деформации и влияние работ на соседние здания.",
    ),
    "loose_wet": (
        "Оцените разжижение по зондированию и сезонным уровням воды. Рассчитайте остаточные осадки и боковые смещения, проверьте их совместное действие со статической осадкой. Сравните улучшение грунта и свайную схему с расчётом поперечных усилий.",
        "При толчках такой слой может терять прочность. Сваи сами по себе не защищают от бокового смещения грунта.",
    ),
    "fill": (
        "Определите состав, мощность и степень уплотнения насыпи по площади объекта. Сравните замену или уплотнение с плитой и свайным вариантом.",
        "Неоднородная насыпь может оседать неравномерно.",
    ),
}


def surface(project, ground):
    case = project.ground_condition
    if case in GROUND:
        a, r = GROUND[case]
        return case, a, r
    source = ground["isric"]
    data = source.get("data") or {}
    row = next((x for x in data.get("profile", []) if x["depth_cm"] == "100-200"), {})
    parts = {k: row.get(k) for k in ("sand", "silt", "clay")}
    if (
        source["status"] in ("local", "cached", "updated", "fallback")
        and data.get("scope") != "regional"
        and all(v is not None for v in parts.values())
    ):
        key = max(parts, key=parts.get)
        if parts[key] <= 50:
            key = "mixed"
        action, reason = {
            "sand": (
                "Проверьте плотность песка и уровень подземных вод. Если песок рыхлый и водонасыщенный, оцените риск разжижения при толчках и остаточную осадку.",
                "Проведите зондирование и проследите, как меняется уровень воды по сезонам.",
            ),
            "clay": (
                "Определите пластичность, влажность и сжимаемость грунта. Рассчитайте длительную осадку и при наличии набухающих глин предусмотрите защиту от замачивания.",
                "При изменении влажности глинистые прослои могут деформироваться.",
            ),
            "silt": (
                "Проверьте пластичность и водонасыщение слоя. Оцените изменение прочности при замачивании и циклическом нагружении.",
                "Поведение пылеватого грунта зависит от содержания воды и пластичности.",
            ),
            "mixed": (
                "Сопоставьте разрезы в местах разных нагрузок. При чередовании слоёв рассчитайте разность осадок на их границах.",
                "Усреднённые доли могут скрыть слабую прослойку.",
            ),
        }[key]
        return key, action, reason
    return (
        "unknown",
        "Совместите разрезы скважин с планом нагрузок. Определите глубину несущего слоя и сезонный уровень воды. Сравните допустимые и расчётные осадки.",
        "Данных о составе основания в точке недостаточно для выбора его типа и глубины заложения.",
    )


def special_measures(policy, ids):
    return any(set(group) <= ids for group in policy["seismic_measures"])


def event_context(project, stats, context, *, recent=False):
    """У чисел из каталога свои границы, период и порог магнитуды."""
    area = (
        "в выбранном контуре"
        if project.polygon
        else f"в радиусе {decimal(project.radius_km)} км"
    )
    start = context["observed_from"] if recent else project.start_year
    period = (
        f"{start} г."
        if start == project.end_year
        else f"{start}–{project.end_year} гг."
    )
    count = stats["new_m6_count" if recent else "m6_count"]
    if not count:
        return ""
    if 11 <= count % 100 <= 14:
        noun = "землетрясений"
    elif count % 10 == 1:
        noun = "землетрясение"
    elif count % 10 in (2, 3, 4):
        noun = "землетрясения"
    else:
        noun = "землетрясений"
    return (
        f"За {period} {area} зарегистрировали {count} {noun} "
        f"с Mw ≥ {context['observed_mw']}."
    )


def wave_context(ground, context):
    if ground["basis"] == "survey":
        return f"По отчёту об изысканиях Vs30 составляет {context['vs30']} м/с."
    if ground["basis"] == "grid":
        return f"По карте USGS оценка Vs30 составляет {context['vs30']} м/с."
    return ""


def seismic_context(project, ground, ids, stats, context):
    """Выбираем сведения для текста из уже сработавших правил."""
    zoning = (
        "По заключению о районировании площадка требует дополнительного изучения."
        if "R03" in ids
        else ""
    )
    forecast = (
        f"В ячейке участка вероятность хотя бы одного события с Mw ≥ 6 "
        f"за {project.year} год — {context['probability']}."
        if ids & {"R13", "R14"}
        else ""
    )
    waves = wave_context(ground, context) if ids & {"R19", "R20", "R23"} else ""
    events = event_context(project, stats, context)
    recent = event_context(project, stats, context, recent=True) if "R15" in ids else ""
    # Если для отбора понадобилась пара показателей, не теряем второй.
    trigger = zoning or forecast
    if not zoning and "R20" in ids:
        trigger = f"{forecast} {waves}"
    elif not zoning and "R14" in ids and recent:
        trigger = f"{forecast} {recent}"
    if not trigger:
        trigger = waves or recent or events or context["forecast_gap"]
    if not trigger and "R09" in ids:
        trigger = (
            f"За {context['period']} в радиусе 200 км нет записей с Mw ≥ {decimal(project.min_mw)}. "
            "Отсутствие записей не исключает сильных толчков."
        )
    network_signal = zoning or recent or forecast
    if "R20" in ids and not zoning:
        network_signal = (
            waves
            + " Уточните, как местные грунты влияют на перемещения здания при толчках."
        )
    return {
        "frame": trigger,
        "response": trigger,
        "shaft": trigger,
        "escape": events or zoning or forecast,
        "systems": network_signal,
    }


def decimal(value):
    return str(value).removesuffix(".0").replace(".", ",")


def soil_context(key, ground):
    """Сведения из отчёта, пригодной ячейки или объяснение нехватки данных."""
    if key in GROUND:
        return {
            "competent": "По изысканиям на участке выявлен несущий слой.",
            "loose_wet": "В отчёте указан рыхлый водонасыщенный песок.",
            "weak": "В отчёте отмечен слабый сжимаемый слой.",
            "expansive": "По изысканиям на участке выявлены набухающие грунты.",
            "fill": "По данным изысканий на участке есть насыпной грунт.",
        }[key]
    source = ground["isric"]
    data = source.get("data") or {}
    if key == "unknown":
        if source["status"] == "stale":
            return "Профиль почвы устарел."
        if data.get("scope") == "regional" and data.get("offset_km") is not None:
            return f"Доступен только обзорный профиль почвы с центром ячейки в {decimal(data['offset_km'])} км от точки."
        return ""
    row = next(r for r in data["profile"] if r["depth_cm"] == "100-200")
    names = {"sand": "песка", "silt": "пылеватых частиц", "clay": "глины"}
    if key == "mixed":
        values = ", ".join(f"{names[k]} — {decimal(row[k])} %" for k in names)
        return f"В слое 1–2 м по карте SoilGrids ни одна фракция не преобладает. Доля {values}."
    return f"По карте SoilGrids на глубине 1–2 м доля {names[key]} составляет {decimal(row[key])} %."


def compose(key, lead, action, reason):
    """Связываем факт, последствие и действие в одном абзаце карточки."""
    if key in {"sand", "clay", "silt"}:
        first, _, rest = action.partition(". ")
        return f"{first}, поскольку {lead[0].lower()}{lead[1:]} {reason} {rest}".strip()
    if key in {"escape", "frame", "fill", "settlement", "monitor", "air"}:
        body = f"{reason.removesuffix('.')}, поэтому {action[0].lower()}{action[1:]}"
    elif key in {"systems", "rock", "water", "shaft", "response"}:
        first, _, rest = action.partition(". ")
        body = f"{first}. {reason} {rest}"
    else:
        body = f"{reason} {action}"
    return f"{lead} {body}".strip()


def guidance(project: Assessment, ground, ids, policy, stats, context):
    cards = []
    signals = seismic_context(project, ground, ids, stats, context)

    def add(key, title, owner, action, reason, result):
        lead = signals.get(key, "")
        recommendation = compose(key, lead, action, reason)
        cards.append(
            dict(
                key=key,
                title=title,
                owner=owner,
                action=action,
                reason=" ".join(part for part in (lead, reason) if part),
                recommendation=recommendation,
                result=result,
            )
        )

    mine = project.building_type == "mine"
    high = special_measures(policy, ids)
    movement = project.ground_condition in ("weak", "fill", "loose_wet", "expansive")
    if mine:
        add(
            "rock",
            "Устойчивость выработок и крепь",
            "Геомеханик",
            "Наложите трассы стволов и выработок на разрезы разломов и трещиноватости. Рассчитайте перераспределение напряжений по этапам проходки и добычи. Выделите участки с разными требованиями к крепи.",
            "Нагрузка на кровлю и борта зависит от глубины, ориентации трещин и соседних выработок. Карта поверхности этих данных не даёт.",
            "Карта геомеханических зон и расчёт крепи для каждой зоны.",
        )
        add(
            "monitor",
            "Горные удары и наблюдения",
            "Геомеханик и сейсмолог",
            "Оцените склонность массива к горным ударам. До проходки зафиксируйте фон. Привяжите наблюдения за смещениями и микросейсмичностью к продвижению забоев.",
            "Региональный прогноз землетрясений не учитывает выемку породы.",
            "План наблюдений с обоснованными порогами реагирования и порядком остановки работ.",
        )
        add(
            "water",
            "Водоприток",
            "Гидрогеолог",
            "Нанесите водоносные горизонты, проницаемые нарушения и затопленные выработки. Рассчитайте обычный и аварийный приток, ёмкость водосборников и резерв насосов.",
            "При проходке через водопроводящий разлом приток может резко возрасти. Расход воды для этой шахты пока неизвестен.",
            "Схема водоотлива при отключении основной линии питания.",
        )
        add(
            "air",
            "Проветривание и выход на поверхность",
            "Горный инженер",
            "Рассчитайте распределение воздуха по этапам работ с учётом газов, пыли и техники. Для каждого рабочего горизонта покажите независимые пути выхода и разберите потерю одного маршрута.",
            "Дым или обрушение могут одновременно нарушить проветривание и доступ к стволу.",
            "Согласованные схемы вентиляции, газового контроля, связи и выхода людей.",
        )
        if high:
            add(
                "shaft",
                "Смещения ствола и потеря питания",
                "Горный инженер и конструктор",
                "Для участков пересечения ствола с разломами определите расчётные смещения по местным исследованиям. Рассчитайте деформации крепи, направляющих подъёма и трубопроводов. Разнесите резервные линии связи и питания по независимым трассам.",
                "Смещение на одном участке может вывести из строя подъём и проложенные рядом коммуникации.",
                "Узлы сопряжений и схема сохранения связи, вентиляции и водоотлива при повреждении ствола.",
            )
    elif high:
        add(
            "frame",
            "Каркас и передача нагрузок",
            "Конструктор",
            "Сравните схемы каркаса по кручению и перекосам этажей. Задайте расчётный спектр по местным нормам с учётом грунтового разреза. Покажите передачу усилий от перекрытий до фундамента.",
            "При толчках деформации могут сосредоточиться на менее жёстком этаже.",
            "Схема несущих элементов, расчёт перемещений и узлов крепления фасада.",
        )
    elif ids.intersection(policy["local_response"]):
        add(
            "response",
            "Расчётное воздействие",
            "Сейсмолог и конструктор",
            "Сопоставьте местное районирование с профилем скоростей по глубине. Задайте параметры колебаний для расчёта здания по применимым нормам.",
            "Для расчёта здания нужно установить, какие колебания возможны на самом участке.",
            "Параметры воздействия для сравнения конструктивных схем.",
        )
    key, action, reason = surface(project, ground)
    signals[key] = soil_context(key, ground)
    if movement:
        signals["settlement"] = signals[key]
    if key == "unknown" and not signals[key] and ground["basis"] != "none":
        signals[key] = wave_context(ground, context)
        reason = "По скорости волн нельзя определить глубину несущего слоя и уровень подземных вод."
    if key == "weak":
        action += " Определите сжимаемость слоёв и разность осадок."
    add(
        key,
        "Основание устья и надшахтных сооружений" if mine else "Основание и осадки",
        "Геотехник",
        action,
        reason,
        "Разрез устья и расчёт осадок наземных опор."
        if mine
        else "Разрез под пятном здания и обоснование варианта основания по осадкам и несущей способности.",
    )
    if not mine:
        escape, why, systems, why_systems = ROUTES[project.building_type]
        if high:
            add(
                "escape",
                "Эвакуация после толчков",
                "Архитектор",
                escape + " Покажите на плане обход на случай блокировки одного выхода.",
                why,
                "План доступных маршрутов и узлы крепления элементов над проходами.",
            )
            add(
                "systems",
                "Устойчивость инженерных сетей",
                "Инженер по сетям",
                systems
                + " Рассчитайте смещения на вводах и в местах пересечения швов, подберите соединения с нужным запасом хода.",
                why_systems,
                "Узлы вводов и схема локального отключения повреждённых участков.",
            )
        elif movement:
            add(
                "settlement",
                "Вводы при осадке",
                "Инженер по сетям",
                "Рассчитайте относительную осадку стены и наружной трассы. Подберите узел ввода по полученному перемещению.",
                "Разная осадка трубы и основания создаёт усилия на вводе.",
                "Чертёж проходки с допустимым перемещением.",
            )
    return cards


def restriction(design):
    """Ограничение конкретного проекта никогда не определяет характеристики участка."""
    if design.review not in ("prohibited", "conditional"):
        return None
    blocked = design.review == "prohibited"
    return dict(
        code="stop" if blocked else "hold",
        title="По этой редакции проекта строительство запрещено"
        if blocked
        else "В проекте остаются невыполненные условия",
        detail=f"{design.review_ref} — {design.condition}",
        action="Не продолжайте работы по этой редакции. Уточните область запрета и возможность переработки проекта."
        if blocked
        else "Согласуйте устранение указанных ограничений до принятия проектного решения.",
    )


def classify_site(policy, ids):
    """Выбираем категорию участка независимо от требований к самому зданию."""
    signals = {
        k: bool(ids.intersection(keys)) for k, keys in policy["site_signals"].items()
    }
    return next(
        row
        for row in policy["sites"]
        if all(signals[k] == v for k, v in row["when"].items())
    )


def site_assessment(policy, decision, stats, context):
    site = classify_site(policy, {hit["rule_id"] for hit in decision["hits"]})
    facts = decision["facts"]
    soil = {
        "competent": "Несущий слой указан в отчёте",
        "weak": "Слабый сжимаемый слой",
        "loose_wet": "Рыхлый водонасыщенный песок",
        "expansive": "Набухающие грунты",
        "fill": "Насыпной грунт",
        "unknown": "Слой под зданием не уточнён",
    }[facts["ground_condition"]]
    if facts["vs30_source"] != "none":
        source = "по карте" if facts["vs30_source"] == "grid" else "по отчёту"
        soil += f" · Vs30 {context['vs30']} м/с {source}"
    area = "В радиусе 200 км"
    history = (
        f"Максимум Mw {context['maximum']} · число событий Mw ≥ {context['observed_mw']} — {stats['m6_count']}"
        if stats["count"]
        else "По заданным условиям событий нет"
    )
    forecast = (
        context["probability"] + " за " + str(context["year"]) + " г."
        if facts["forecast_state"] == "available"
        else "Нет применимого прогноза"
    )
    return dict(
        code=site["code"],
        title=site["title"],
        next=site["next"],
        profile=[
            dict(label=area + " · " + context["period"], value=history),
            dict(label="Вероятность события Mw ≥ 6 в ячейке", value=forecast),
            dict(label="Грунты площадки", value=soil),
        ],
    )


def prepare_brief(policy, decision, project, ground, result, stats, context):
    site = site_assessment(policy, decision, stats, context)
    design = project.design
    mine = project.building_type == "mine"
    if mine:
        site["title"] = "Поверхность · " + site["title"].lower()
        site["next"] = (
            "Сопоставьте положение устья с зонами разломов и условиями основания. Устойчивость подземных выработок оценивается отдельно."
        )
        site["profile"][2]["value"] = site["profile"][2]["value"].replace(
            "под зданием", "у устья"
        )
    limit = restriction(design)
    title = site["title"]
    now = site["next"]
    if limit:
        title = limit["title"]
        now = site["title"] + ". " + limit["action"]
    position = "Оценка предварительная. Данных изысканий под пятном здания пока нет."
    if project.site_soil == "available":
        position = "Учтены введённые сведения об изысканиях. Проверьте, что разрез охватывает всё предполагаемое пятно здания."
    if decision["facts"]["forecast_state"] != "available" or not stats["count"]:
        position += " Сейсмических данных недостаточно для полного сравнения участков."
    if design.review == "approved":
        position += " Согласование конкретного проекта не отменяет проверок участка."
    if mine:
        position = "Оценка относится к поверхности. Без данных о глубине, напряжениях и трещиноватости массива прогноз горных ударов недоступен."
    refs = [
        ("survey", "Изыскания", project.survey_ref),
        ("special", "Особые условия", design.special_ref),
        ("seismic", "Конструкции", design.seismic_ref),
        ("escape", "Эвакуация", design.escape_ref),
        ("utilities", "Инженерные сети", design.utilities_ref),
        ("foundation", "Фундамент", design.foundation_ref),
        ("review", "Заключение по проекту", design.review_ref),
    ]
    result.update(
        site=site,
        restriction=limit,
        verdict=limit["code"] if limit else site["code"],
        recommendation=title,
        now=now,
        position=position,
        design=guidance(
            project,
            ground,
            {hit["rule_id"] for hit in decision["hits"]},
            policy,
            stats,
            context,
        ),
        verified=[dict(key=k, task=t, reference=ref) for k, t, ref in refs if ref],
    )
