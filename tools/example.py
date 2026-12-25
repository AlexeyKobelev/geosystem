"""Создать отчёт для примера через работающий REST API."""

import json
from pathlib import Path

import httpx

root = Path(__file__).resolve().parents[1]
with httpx.Client(base_url="http://127.0.0.1:8080", timeout=90, trust_env=False) as api:
    project = json.loads((root / "examples/project.json").read_text(encoding="utf-8"))
    res = api.post("/v1/assessments", json=project)
    res.raise_for_status()
    entry = res.json()
    print(entry["decision"]["message"])
    print(entry["stats"])
    pdf = api.get(entry["report_url"])
    pdf.raise_for_status()
    out = root / "data" / ("report_" + entry["id"] + ".pdf")
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(pdf.content)
    print(out)
    if entry.get("hazard_map"):
        image = api.get(entry["hazard_map"]["image_url"])
        image.raise_for_status()
        path = out.with_suffix(".png")
        path.write_bytes(image.content)
        print(path)
