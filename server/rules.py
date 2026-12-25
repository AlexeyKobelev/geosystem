"""Проверка условий учебной базы знаний GeoSystem. Не инженерное заключение."""

from datetime import date
from pathlib import Path

import yaml

from .advice import synthesize

RULE_FILE = Path(__file__).with_name("decision_rules.yaml")


def load_rules(path=RULE_FILE):
    with open(path, encoding="utf-8") as file:
        return yaml.safe_load(file)


def stage_for(start_date: date | None, handover_date: date | None, as_of: date) -> str:
    """Сравниваем календарные даты в часовом поясе площадки."""
    if start_date is None and handover_date is None:
        return "planning"
    if start_date is None or handover_date is None or handover_date < start_date:
        raise ValueError("Начало сдачи предшествует началу работ")
    if as_of < start_date:
        return "before_start"
    if as_of < handover_date:
        return "before_handover"
    return "handover_or_later"


def matches(conditions, facts):
    return all(
        facts[k] in (v if isinstance(v, list) else [v]) for k, v in conditions.items()
    )


def evaluate(spec, facts):
    """Формирует учебную рекомендацию из проверенных фактов. Сетевые вызовы отсутствуют."""
    fields = spec["facts"]
    if set(facts) != set(fields):
        raise ValueError("Набор фактов отличается от спецификации")
    for key, value in facts.items():
        if value not in fields[key]:
            raise ValueError(f"Недопустимое значение поля {key}")
    for c in spec["constraints"]:
        if matches(c["if"], facts) and not matches(c["require"], facts):
            raise ValueError("Условия применимости результатов противоречат друг другу")

    candidates = {spec["default_status"]}
    review_ids, gap_ids = [], []
    hits, hidden = [], set()
    for rule in spec["rules"]:
        if not matches(rule["when"], facts):
            continue
        if "status" in rule:
            candidates.add(rule["status"])
            if rule["status"] == "review_required":
                review_ids.append(rule["id"])
            elif rule["status"] == "needs_data":
                gap_ids.append(rule["id"])
        hidden.update(rule.get("suppress", []))
        hits.append(
            {
                "rule_id": rule["id"],
                "facts": {k: facts[k] for k in rule["when"]},
                "explanation": rule.get("reason") or rule["limitation"],
                "action": rule["action"],
            }
        )
    status = next(s for s in spec["status_order"] if s in candidates)
    flags = {"expert": bool(review_ids), "gaps": bool(gap_ids)}
    outcome = next(
        row["code"] for row in spec["advice"]["outcomes"] if matches(row["when"], flags)
    )
    return {
        "outcome": outcome,
        "review_rule_ids": review_ids,
        "gap_rule_ids": gap_ids,
        "version": spec["version"],
        "state": spec["state"],
        "status": status,
        "message": spec["statuses"][status],
        "suppress": sorted(hidden),
        "hits": hits,
    }


def decide(spec, project, stats, forecast, reason, ground):
    """Диагностика Mc относится только к порогу Mw 6 годовой модели."""
    values = forecast["values"] if forecast else None
    valid = values and values["mc_status_m6"] == "estimated_below_threshold"
    facts = dict(
        building_type=project.building_type,
        hazard_layer=project.zoning_review
        if project.zoning_review in ("missing", "incompatible")
        else "applicable",
        zone_review=project.zoning_review
        if project.zoning_review in ("standard_review", "enhanced_review")
        else "unclassified",
        site_soil=project.site_soil,
        ground_condition=project.ground_condition,
        historic_m6="observed"
        if stats["m6_count"] > stats["new_m6_count"]
        else "no_match",
        vs30_source=ground["basis"],
        vs30_band=ground["band"],
        soil_texture=ground["texture"],
        catalog_quality="suitable_m6" if valid else "unverified",
        forecast_state="available"
        if valid
        else ("insufficient_data" if values else reason),
        project_stage=stage_for(
            project.start_date, project.handover_date, project.as_of
        ),
        event_history="nonempty" if stats["count"] else "empty",
        screening=values["screening_priority"] if valid else "unavailable",
        new_m6="observed" if stats["new_m6_count"] else "no_match",
    )
    decision = evaluate(spec, facts)
    decision["facts"] = facts
    decision["advice"] = synthesize(
        spec["advice"], decision, project, stats, forecast, ground
    )
    decision["verdict"] = decision["advice"]["verdict"]
    decision["message"] = decision["advice"]["recommendation"]
    return decision
