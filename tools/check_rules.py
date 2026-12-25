"""Полный перебор перечислений из проекта правил, без генерации сейсмических данных."""

from collections import Counter
from datetime import date, timedelta
from itertools import product
from math import prod

from server.construction import classify_site, special_measures
from server.rules import evaluate, load_rules, matches, stage_for

if not __debug__:
    raise RuntimeError("Для проверок запустите Python без флага -O")
spec = load_rules()
facts = spec["facts"]
rules = spec["rules"]
assert len(rules) == len({r["id"] for r in rules}) == 35
assert set(spec["status_order"]) == set(spec["statuses"])
assert spec["default_status"] in spec["status_order"]
for rule in rules:
    assert rule["action"] and ("reason" in rule or "limitation" in rule)
    assert rule.get("status", spec["default_status"]) in spec["status_order"]
    for key, values in rule["when"].items():
        assert set(values if isinstance(values, list) else [values]) <= set(facts[key])
policy = spec["advice"]
for section in ("limitations", "warnings"):
    for row in policy[section]:
        refs = set(row["any"] + row.get("unless", []) + row.get("include", []))
        assert refs <= {r["id"] for r in rules}
        assert set(row.get("variants", {})) <= set(row["any"])
traces, statuses, outcomes = Counter(), Counter(), Counter()
# Условия на независимые группы переменных проверяем до декартова произведения.
# Для каждого недопустимого сочетания внутри группы сверяем отказ evaluate.
blocks = [
    ("vs30_source", "vs30_band", "site_soil", "ground_condition"),
    ("hazard_layer", "zone_review"),
    (
        "event_history",
        "new_m6",
        "historic_m6",
        "catalog_quality",
        "forecast_state",
        "screening",
    ),
    ("project_stage", "building_type", "soil_texture"),
]
assert sorted(k for block in blocks for k in block) == sorted(facts)


def keys(c):
    return set(c["if"]) | set(c["require"])


assert all(
    any(keys(c).issubset(block) for block in blocks) for c in spec["constraints"]
)


def valid(block):
    constraints = [c for c in spec["constraints"] if keys(c).issubset(block)]
    for values in product(*(facts[k] for k in block)):
        record = dict(zip(block, values))
        ok = all(
            not matches(c["if"], record) or matches(c["require"], record)
            for c in constraints
        )
        yield record, ok


pools = [list(valid(block)) for block in blocks]
options = [[r for r, ok in entries if ok] for entries in pools]
sample = {k: v for pool in options for k, v in pool[0].items()}
for entries in pools:
    for partial, ok in entries:
        try:
            evaluate(spec, sample | partial)
        except ValueError:
            assert not ok
        else:
            assert ok
rejects = prod(map(len, pools)) - prod(map(len, options))
sites = Counter()
for parts in product(*options):
    record = {k: v for part in parts for k, v in part.items()}
    result = evaluate(spec, record)
    status, excluded = result["status"], set(result["suppress"])
    ids = {x["rule_id"] for x in result["hits"]}
    assert len(ids & {"R04", "R16", "R25", "R26", "R27", "R34"}) == 1
    assert (result["outcome"] in ("review_and_complete", "review")) == bool(
        result["review_rule_ids"]
    )
    assert (result["outcome"] in ("review_and_complete", "complete")) == bool(
        result["gap_rule_ids"]
    )
    assert set(result["review_rule_ids"] + result["gap_rule_ids"]) <= ids
    assert special_measures(policy, ids) == (
        bool(ids & {"R03", "R13", "R20"}) or {"R14", "R15"} <= ids
    )
    stage_rules = ids.intersection(policy["stages"])
    assert len(stage_rules) == 1
    outcomes[result["outcome"]] += 1
    site = classify_site(policy, ids)["code"]
    sites[site] += 1
    assert (
        site
        == classify_site(
            policy, ids - stage_rules - {"R04", "R16", "R25", "R26", "R27", "R34"}
        )["code"]
    )
    if site == "candidate":
        assert (
            record["event_history"] == "nonempty"
            and record["forecast_state"] == "available"
        )
        assert not ids.intersection(
            {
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
                "R35",
                "R32",
            }
        )
    if ids.intersection({"R29", "R30", "R31", "R35"}):
        assert site in ("complex", "geotechnical")
    traces.update(ids)
    statuses[status] += 1
    assert (status == "review_required") == bool(
        {
            "R03",
            "R04",
            "R13",
            "R15",
            "R16",
            "R19",
            "R20",
            "R29",
            "R30",
            "R31",
            "R35",
            "R34",
        }
        & ids
    )
    assert (record["forecast_state"] != "available") == ("forecast" in excluded)
    assert ("zone_class" in excluded) == (record["zone_review"] == "unclassified")
    assert ("historical_count" in excluded) == (
        record["event_history"] == "unavailable"
    )
    assert ("historical_maximum" in excluded) == (record["event_history"] != "nonempty")
    assert len({"R07", "R08", "R12", "R28"} & ids) == 1
    if record["hazard_layer"] != "applicable":
        assert status != "summary_ready" and "R01" in ids
    if record["site_soil"] == "missing":
        assert status != "summary_ready" and "R05" in ids
    assert len(ids & {"R17", "R18", "R21"}) == 1
    assert ("R19" in ids) == (record["vs30_band"] == "low")
    assert ("R20" in ids) == (
        record["vs30_band"] in {"low", "middle"}
        and record["screening"] in {"priority", "review"}
    )
    assert ("R22" in ids) == (record["soil_texture"] == "sand")
    if record["building_type"] == "hospital":
        assert "R04" in ids
assert set(sites) == {s["code"] for s in policy["sites"]}
print("Ветви оценки площадки", dict(sites))
assert stage_for(None, None, date.today()) == "planning"
assert set(traces) == {r["id"] for r in rules}
assert sum(statuses.values()) > 0
assert set(outcomes) == {"review_and_complete", "review", "complete", "compare"}
print("Ветви рекомендаций", dict(outcomes))
# Граничные случаи относительно текущего дня. Календарные данные проекта не нужны.
a = date.today()
b = a + timedelta(days=1)
assert stage_for(a, b, a - timedelta(days=1)) == "before_start"
assert stage_for(a, b, a) == "before_handover"
assert stage_for(a, b, b) == "handover_or_later"
assert stage_for(a, a, a) == "handover_or_later"
try:
    stage_for(b, a, a)
except ValueError:
    pass
else:
    raise AssertionError("Не обнаружен неверный порядок дат")
print("Охвачено правил:", len(traces))
print("Проверено допустимых сочетаний:", sum(statuses.values()))
print("Отклонено противоречивых сочетаний:", rejects)
print("Проверки календарных границ пройдены.")
