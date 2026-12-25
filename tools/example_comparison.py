"""Демонстрация на трёх точках в Японии. Требуется работающий локальный API."""

import argparse
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
POINTS = (
    ("Токио", 35.68, 139.69),
    ("Тиба", 35.6074, 140.1065),
    ("Кавасаки", 35.5308, 139.7029),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "comparison")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    project = json.loads(
        (ROOT / "examples" / "project_recommendations.json").read_text(encoding="utf-8")
    )
    with httpx.Client(base_url=args.url, trust_env=False, timeout=100) as api:
        ids = []
        for name, lat, lon in POINTS:
            result = (
                api.post(
                    "/v1/assessments",
                    json=dict(project, name=name, latitude=lat, longitude=lon),
                )
                .raise_for_status()
                .json()
            )
            if not ids:
                pdf = api.get(result["report_url"]).raise_for_status()
                (args.output / "GeoSystem_Shaking.pdf").write_bytes(pdf.content)
            ids.append(result["id"])
        request = {"ids": ids}
        comparison = api.post("/v1/comparisons", json=request).raise_for_status().json()
        for row in comparison["rows"]:
            print(row["name"], *row["formatted"].values(), sep=" · ")
        print(comparison["message"])
        print(*comparison["reasons"], sep="\n")
        report = api.post("/v1/comparisons/report.pdf", json=request).raise_for_status()
        (args.output / "GeoSystem_Comparison.pdf").write_bytes(report.content)
        print("Отчёты сохранены в", args.output)


if __name__ == "__main__":
    main()
