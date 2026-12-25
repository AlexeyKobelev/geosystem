"""Интеграционные проверки трёх процессов на исходных данных из архива, без подмены моделей."""

import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from PIL import Image

import run
from server import catalog

ROOT = catalog.ROOT
PROJECT = json.loads((ROOT / "examples/project.json").read_text(encoding="utf-8"))
SITE = {k: PROJECT[k] for k in ("latitude", "longitude")}
SAMPLE = (ROOT / "examples/usgs.geojson").read_bytes()


class Backend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        path = Path(temp.name) / "tests.db"
        env = patch.dict(
            os.environ,
            GEOSYSTEM_DB=str(path),
            COLLECTOR_PORT="18503",
            MODEL_PORT="18501",
            API_PORT="18502",
            SYNC_MINUTES="0",
            ADMIN_KEY="integration",
        )
        env.start()
        cls.addClassCleanup(env.stop)
        db = patch.object(catalog, "DB", path)
        db.start()
        cls.addClassCleanup(db.stop)
        catalog.init()
        # Отложим одно реальное событие до импорта. Сверим обновление каталога после запуска.
        row = catalog.parse(SAMPLE, "geojson", "usgs")[0]
        with catalog.connection(True) as db:
            db.execute("DELETE FROM events WHERE source='usgs' AND id=?", (row[1],))
        cls.children = []
        cls.addClassCleanup(run.stop, cls.children)
        run.start(cls.children)
        cls.api = httpx.Client(
            base_url="http://127.0.0.1:18502", trust_env=False, timeout=100
        )
        cls.addClassCleanup(cls.api.close)

    def upload(self, raw, name="input.geojson"):
        return self.api.post(
            "/v1/events/upload",
            files={"file": (name, raw)},
            headers={"X-Admin-Key": "integration"},
        )

    def test_browser_assets(self):
        page = self.api.get("/")
        self.assertIn("no-cache", page.headers["cache-control"])
        version = self.api.get("/openapi.json").json()["info"]["version"]
        assets = re.findall(r'"/web/[^"]+?\.(?:css|js)[^"]*"', page.text)
        self.assertTrue(assets)
        for link in assets:
            url = link.strip('"')
            self.assertTrue(url.endswith("?v=" + version), url)
            response = self.api.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertIn("no-cache", response.headers["cache-control"])
        for control in ("layerList", "tiles", "stage", "editor", "report", "screenTitle"):
            self.assertIn(f'id="{control}"', page.text)
        self.assertNotRegex(
            page.text, r'<footer|href="/docs"|name="(?:start_date|handover_date)"'
        )

    def test_api_contract(self):
        for url in [
            "/health/ready",
            "/health/live",
            "/v1/events",
            "/v1/events/imports",
            "/v1/rules",
            "/v1/models",
            "/openapi.json",
            "/docs",
        ]:
            self.assertEqual(self.api.get(url).status_code, 200, url)
        self.assertEqual(self.api.get("/health/ready").json()["cells"], 41162)
        self.assertEqual(self.api.post("/v1/events/sync", json={}).status_code, 403)
        self.assertEqual(self.api.get("/v1/assessments/unknown").status_code, 404)
        self.assertEqual(
            self.api.post("/v1/predict", json=dict(SITE, latitude=99)).status_code, 422
        )
        self.assertEqual(
            self.api.post(
                "/v1/assessments", json=dict(PROJECT, handover_date="2024-01-01")
            ).status_code,
            422,
        )

    def test_b_annual(self):
        row = self.api.post(
            "/v1/predict", json={"latitude": 35.68, "longitude": 139.69, "year": 2026}
        ).json()["values"]
        self.assertAlmostEqual(row["p_m6"], 0.160851, places=6)
        self.assertEqual(row["screening_priority"], "priority")
        p = [row["p_" + k] for k in ["m45", "m50", "m52", "m6", "m7"]]
        self.assertEqual(sorted(p, reverse=True), p)
        self.assertLessEqual(row["m6_q05"], row["m6_q50"])
        self.assertLessEqual(row["m6_q50"], row["m6_q95"])
        self.assertEqual(
            self.api.post("/v1/predict", json=dict(SITE, year=2027)).status_code, 409
        )
        with self.assertRaises(ValueError):
            catalog.seal(catalog.today().year, "", "")

    def test_c_charts_and_report(self):
        response = self.api.post("/v1/assessments", json=PROJECT)
        self.assertEqual(response.status_code, 201, response.text[:300])
        doc = response.json()
        self.assertEqual(doc["stats"]["count"], 2285)
        self.assertEqual(doc["stats"]["new_m6_count"], 4)
        self.assertEqual(doc["decision"]["status"], "review_required")
        self.assertTrue(
            {"R01", "R07", "R14", "R15"}
            <= {r["rule_id"] for r in doc["decision"]["hits"]}
        )
        self.assertEqual(self.api.get("/v1/assessments/" + doc["id"]).json(), doc)
        self.assertEqual(self.api.get("/v1/assessments").json()[0]["id"], doc["id"])
        pdf = self.api.get(doc["report_url"])
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        for key in ["annual", "magnitude", "depth", "probability"]:
            image = self.api.get(f"/v1/assessments/{doc['id']}/charts/{key}.png")
            Image.open(io.BytesIO(image.content)).verify()
        self.assertEqual(sum(doc["charts"]["annual"]["data"][0]["y"]), 2285)

    def test_pdf_navigation_and_fonts(self):
        """Для прогноза и карты есть ссылки только при наличии этих разделов."""
        for year, sections in [(2026, 8), (2030, 6)]:
            with self.subTest(year=year):
                payload = dict(
                    PROJECT,
                    year=year,
                    building_type="mine",
                    include_itrf=False,
                    include_soil=False,
                )
                data = self.api.post("/v1/assessments", json=payload).json()
                self.assertEqual(bool(data["forecast"]), year == 2026)
                response = self.api.get(data["report_url"])
                self.assertEqual(response.status_code, 200)
                pdf = response.content
                self.assertIn(b"+Inter-Regular", pdf)
                self.assertIn(b"+Inter-SemiBold", pdf)
                self.assertIn(b"/Type /Outlines", pdf)
                pages = len(re.findall(rb"/Type /Page\b", pdf))
                self.assertGreaterEqual(pages, sections)
                self.assertEqual(pdf.count(b"/Subtype /Link"), pages * sections)
                # Изображение в отчёте нужно только для сохранённой карты.
                self.assertEqual(pdf.count(b"/Subtype /Image"), int(year == 2026))

    def test_d_files_and_atomicity(self):
        raw = (ROOT / "examples/usgs.csv").read_bytes()
        self.assertEqual(self.upload(raw, "test.csv").json()["changed"], 0)
        self.assertEqual(self.upload(SAMPLE, "model.joblib").status_code, 415)
        before = self.api.get("/v1/events/imports").json()
        self.assertEqual(self.upload(raw + b"bad,row\n", "bad.csv").status_code, 422)
        self.assertEqual(self.upload(b"null").status_code, 422)
        self.assertEqual(before, self.api.get("/v1/events/imports").json())

    def test_decision_for_japan(self):
        project = json.loads(
            (ROOT / "examples/project_decision.json").read_text(encoding="utf-8")
        )
        doc = self.api.post("/v1/assessments", json=project).json()
        d = doc["decision"]
        self.assertEqual(d["outcome"], "review_and_complete")
        self.assertEqual(set(d["review_rule_ids"]), {"R13", "R20"})
        self.assertEqual(set(d["gap_rule_ids"]), {"R01", "R05"})
        plan = d["advice"]
        self.assertFalse(plan["tasks"])
        self.assertEqual(
            [x["key"] for x in plan["design"]],
            ["frame", "unknown", "escape", "systems"],
        )
        self.assertIn("16,09 %", str(plan["warnings"]))
        self.assertIn("255,7", str(plan["warnings"]))
        self.assertIn("15,78", str(plan["limitations"]))
        frame, foundation = plan["design"][:2]
        self.assertIn("16,09 %", frame["recommendation"])
        self.assertIn("255,7 м/с", frame["recommendation"])
        self.assertIn("По карте USGS", frame["recommendation"])
        self.assertIn("15,78 км", foundation["recommendation"])
        self.assertNotIn("доля песка", foundation["recommendation"])
        self.assertIn("После получения разреза", plan["checkpoint"])
        self.assertEqual(d["verdict"], "seismic")
        self.assertNotIn("разжижени", str(plan))
        self.assertNotRegex(
            str(plan).lower(),
            r"выборк|обуч|срез.*мод|неполн|сценар|незакрыт|порог проверки модели",
        )
        self.assertEqual(
            self.api.get("/v1/assessments/" + doc["id"]).json()["decision"], d
        )
        self.assertEqual(
            self.api.get("/v1/assessments").json()[0]["recommendation"],
            plan["recommendation"],
        )

    def test_decision_changes_with_evidence(self):
        # Проверяем контракт ввода по числу из реального узла USGS.
        # Ни измерения, ни заключения в этом тесте не выдаются за документы площадки.
        project = dict(PROJECT, latitude=53.04, longitude=158.31, end_year=2025)
        speed = self.api.post(
            "/v1/soil", json=dict(latitude=53.15, longitude=158.5, include_soil=False)
        ).json()["vs30"]
        project.update(
            site_soil="available",
            survey_vs30=speed,
            survey_ref="Проверка контракта ввода USGS",
            ground_condition="competent",
        )

        def submit(**extra):
            r = self.api.post("/v1/assessments", json=dict(project, **extra))
            self.assertEqual(r.status_code, 201, r.text[:200])
            return r.json()

        base = submit()
        self.assertEqual(base["decision"]["outcome"], "review_and_complete")
        self.assertIn("53,2 %", str(base["decision"]["advice"]["warnings"]))
        self.assertTrue("R22" in str(base["decision"]["advice"]["warnings"]))
        opts = dict(zoning_review="standard_review", zoning_ref="Проверка условия R01")
        regular = submit(**opts)
        # Дату конца периода на графике нельзя использовать для обхода R15.
        self.assertEqual(regular["decision"]["outcome"], "review")
        self.assertEqual(regular["decision"]["status"], "review_required")
        self.assertIn("R15", regular["decision"]["review_rule_ids"])
        unaffected = submit(**dict(opts, latitude=19.44439, longitude=-99.13293))
        self.assertEqual(unaffected["decision"]["outcome"], "compare")
        self.assertEqual(unaffected["decision"]["status"], "summary_ready")
        self.assertEqual(regular["decision"]["gap_rule_ids"], [])
        self.assertNotIn("R01", str(regular["decision"]["hits"]))
        self.assertIn("не выдаёт разрешение", regular["decision"]["advice"]["scope"])
        enhanced = submit(**dict(opts, zoning_review="enhanced_review"))
        self.assertEqual(enhanced["decision"]["outcome"], "review")
        self.assertIn("R03", enhanced["decision"]["review_rule_ids"])
        self.assertEqual(enhanced["forecast"], regular["forecast"])
        self.assertEqual(base["forecast"], regular["forecast"])
        self.assertEqual(
            base["decision"],
            self.api.get("/v1/assessments/" + base["id"]).json()["decision"],
        )
        for review, reason in [("unclassified", "R10"), ("incompatible", "R01")]:
            result = submit(zoning_review=review, zoning_ref="Проверка контракта")
            self.assertIn(reason, result["decision"]["gap_rule_ids"])

    def test_zoning_validation(self):
        for opts in [
            dict(zoning_review="enhanced_review"),
            dict(zoning_ref="Без статуса"),
            dict(zoning_review="unclassified", zoning_ref="   "),
            dict(zoning_review="approved"),
            dict(zoning_review="standard_review", zoning_ref="а" * 141),
        ]:
            self.assertEqual(
                self.api.post(
                    "/v1/assessments", json=dict(PROJECT, **opts)
                ).status_code,
                422,
            )

    def test_document_statuses(self):
        # Тесты контракта, реквизиты здесь не являются реальными заключениями.
        def submit(design, **updates):
            r = self.api.post(
                "/v1/assessments", json={**PROJECT, **updates, "design": design}
            )
            self.assertEqual(r.status_code, 201, r.text[:200])
            return r.json()

        for flag, expected in [("prohibited", "stop"), ("conditional", "hold")]:
            doc = submit(
                dict(
                    review=flag,
                    review_ref="Проверка формы",
                    condition="Тест ограничения",
                )
            )
            plan = doc["decision"]["advice"]
            self.assertEqual(plan["verdict"], expected)
            self.assertEqual(plan["site"]["code"], "seismic")
            self.assertIn("Тест ограничения", plan["restriction"]["detail"])
            self.assertIn(plan["site"]["title"], plan["now"])
            self.assertEqual(self.api.get(doc["report_url"]).status_code, 200)
        signed = dict(review="approved", review_ref="Проверка ввода")
        self.assertEqual(submit(signed)["decision"]["verdict"], "seismic")
        speed = self.api.post("/v1/soil", json=dict(SITE, include_soil=False)).json()[
            "vs30"
        ]
        project = dict(
            site_soil="available",
            survey_vs30=speed,
            survey_ref="Проверка ввода",
            zoning_review="enhanced_review",
            zoning_ref="Проверка ввода",
        )
        design = dict(
            signed,
            seismic_ref="Тест раздела",
            foundation_ref="Тест расчёта",
            escape_ref="Тест маршрутов",
            utilities_ref="Тест сетей",
            foundation="bored",
            excavation_m=2.375,
        )
        incomplete = submit(design, **project)
        self.assertEqual(incomplete["decision"]["verdict"], "seismic")
        design["special_ref"] = "Проверка регистрации дополнительного заключения"
        done = submit(design, **project)
        self.assertEqual(done["decision"]["verdict"], "seismic")
        self.assertEqual(done["forecast"], incomplete["forecast"])
        plan = done["decision"]["advice"]
        self.assertEqual(plan["site"], incomplete["decision"]["advice"]["site"])
        self.assertEqual(
            plan["design"], submit({}, **project)["decision"]["advice"]["design"]
        )
        self.assertIn("R33", done["decision"]["gap_rule_ids"])
        self.assertEqual(len(plan["verified"]), 7)
        self.assertEqual(self.api.get(done["report_url"]).status_code, 200)
        for key in ["escape_ref", "seismic_ref", "utilities_ref", "excavation_m"]:
            with self.subTest(key=key):
                self.assertEqual(
                    submit({**design, key: None}, **project)["decision"]["verdict"],
                    "seismic",
                )

    def test_require_document(self):
        for opts in [
            dict(design={"review": "prohibited"}),
            dict(design={"review": "conditional", "review_ref": "Тест"}),
            dict(design={"review": "approved", "review_ref": "  "}),
            dict(design={"foundation": "driven"}),
            dict(design={"excavation_m": 2.25}),
            dict(design={"excavation_m": -1, "foundation_ref": "Тест"}),
            dict(design={"review_ref": "Тест"}),
            dict(design={"special_ref": " "}),
            dict(ground_condition="weak"),
            dict(site_soil="available", ground_condition="loose_wet"),
        ]:
            with self.subTest(opts=opts):
                self.assertEqual(
                    self.api.post(
                        "/v1/assessments", json=dict(PROJECT, **opts)
                    ).status_code,
                    422,
                )

    def test_early_planning(self):
        project = dict(
            name="Токио",
            latitude=35.68,
            longitude=139.69,
            building_type="residential",
            year=2026,
            end_year=2026,
        )

        def assess(**options):
            result = self.api.post("/v1/assessments", json=dict(project, **options))
            self.assertEqual(result.status_code, 201, result.text[:180])
            return result.json()

        house = assess()
        a = house["decision"]["advice"]
        self.assertEqual(a["stage_rule_id"], "R28")
        self.assertEqual(a["site"]["code"], "seismic")
        self.assertIsNone(a["restriction"])
        self.assertEqual(len(a["site"]["profile"]), 3)
        self.assertNotRegex(
            str(a), r"approval_check|согласован|реквизиты|допустимо|чертеж"
        )
        self.assertFalse(a["tasks"])
        self.assertTrue(self.api.get(house["report_url"]).content.startswith(b"%PDF-"))
        hospital = assess(building_type="hospital")["decision"]["advice"]
        self.assertEqual(a["site"], hospital["site"])
        self.assertNotEqual(a["design"], hospital["design"])
        self.assertIn("медицинских газов", str(hospital["design"]))
        for key in ["start_date", "handover_date"]:
            self.assertEqual(
                self.api.post(
                    "/v1/assessments", json={**project, key: "2028-01-01"}
                ).status_code,
                422,
            )

    def test_site_without_forecast(self):
        # Ограничения из изысканий сохраняются при отсутствии прогноза и событий.
        p = dict(PROJECT, year=2030, min_mw=10, latitude=40.41, longitude=-3.7)

        def submit(**kwargs):
            result = self.api.post("/v1/assessments", json=dict(p, **kwargs)).json()
            return result["decision"]["advice"]

        self.assertEqual(submit()["site"]["code"], "insufficient")
        plan = submit(
            site_soil="available",
            survey_ref="Проверка ввода",
            ground_condition="loose_wet",
        )
        self.assertEqual(plan["site"]["code"], "geotechnical")
        self.assertEqual(plan["design"][1]["key"], "loose_wet")
        self.assertIn("Нет применимого прогноза", str(plan["site"]))

    def test_site_profile(self):
        # Меняется место. Реквизиты проекта не нужны для различения участков.
        for lat, lon, code in [
            (19.44439, -99.13293, "candidate"),
            (46.96497, 142.74001, "conditional"),
        ]:
            p = dict(PROJECT, latitude=lat, longitude=lon, radius_km=200)
            result = self.api.post("/v1/assessments", json=p).json()
            self.assertEqual(result["decision"]["advice"]["site"]["code"], code)
            self.assertEqual(
                result["decision"]["message"],
                result["decision"]["advice"]["site"]["title"],
            )

    def test_mine_and_normal_site(self):
        for kind in ("mine", "residential"):
            for lat, lon in [(35.68, 139.69), (19.44439, -99.13293)]:
                d = self.api.post(
                    "/v1/assessments",
                    json=dict(PROJECT, latitude=lat, longitude=lon, building_type=kind),
                ).json()
                a = d["decision"]["advice"]
                keys = [item["key"] for item in a["design"]]
                self.assertFalse(a["tasks"])
                self.assertEqual("shaft" in keys, kind == "mine" and lat > 30)
                self.assertEqual("air" in keys, kind == "mine")
                self.assertEqual("systems" in keys, kind == "residential" and lat > 30)
                self.assertEqual("escape" in keys, kind == "residential" and lat > 30)
                if kind == "mine":
                    self.assertTrue({"rock", "water", "monitor"} <= set(keys))
                    self.assertNotIn("квартир", str(a))
                    self.assertEqual(self.api.get(d["report_url"]).status_code, 200)

    def test_inline_site_recommendations(self):
        # У этой ячейки локального снимка SoilGrids доля песка в слое 1–2 м равна 52,1 %.
        project = dict(PROJECT, latitude=53.517612, longitude=158.380791)
        response = self.api.post("/v1/assessments", json=project)
        self.assertEqual(response.status_code, 201)
        doc = response.json()
        cards = {
            item["key"]: item["recommendation"]
            for item in doc["decision"]["advice"]["design"]
        }
        from server.advice import percent

        self.assertIn(percent(doc["forecast"]["values"]["p_m6"]), cards["frame"])
        self.assertIn("2026 год", cards["frame"])
        self.assertIn("200 км", cards["escape"])
        self.assertIn(str(doc["stats"]["m6_count"]) + " землетрясен", cards["escape"])
        self.assertIn("52,1 %", cards["sand"])
        self.assertIn("1–2 м", cards["sand"])
        self.assertIn("поскольку", cards["sand"])
        self.assertNotIn("вероятность повреждения", str(cards).lower())
        self.assertNotIn("52,1 %", cards["systems"])
        self.assertNotIn("52,1 %", cards["frame"])
        self.assertNotIn("R14", str(cards))

    def test_inline_no_forecast(self):
        project = dict(
            PROJECT,
            year=2030,
            min_mw=10,
            zoning_review="enhanced_review",
            zoning_ref="Проверка условия",
            site_soil="available",
            ground_condition="fill",
            survey_ref="Проверка ввода",
        )
        response = self.api.post("/v1/assessments", json=project)
        self.assertEqual(response.status_code, 201)
        cards = {
            item["key"]: item["recommendation"]
            for item in response.json()["decision"]["advice"]["design"]
        }
        self.assertIn("районирован", cards["frame"])
        self.assertIn("насып", cards["fill"])
        self.assertNotIn("SoilGrids", str(cards))
        self.assertNotIn("%", str(cards))
        self.assertEqual(response.json()["stats"]["count"], 0)
        self.assertIn("зарегистрировали", str(cards))
        self.assertGreater(response.json()["impact"]["m6_count"], 0)

    def test_texture_selection(self):
        from server.construction import surface
        from types import SimpleNamespace

        p = SimpleNamespace(ground_condition="unknown")
        for key in ["sand", "silt", "clay", "mixed"]:
            row = dict(depth_cm="100-200", sand=34, silt=33, clay=33)
            if key != "mixed":
                row.update(
                    {
                        name: 60 if name == key else 20
                        for name in ("clay", "sand", "silt")
                    }
                )
            g = {"isric": {"data": {"profile": [row]}, "status": "local"}}
            self.assertEqual(surface(p, g)[0], key)
            for status in ("regional", "stale", "unavailable"):
                g["isric"]["status"] = status
                self.assertEqual(surface(p, g)[0], "unknown")

    def test_ground_cases(self):
        for case, word in [
            ("weak", "сжимаемость"),
            ("loose_wet", "разжижение"),
            ("fill", "насыпи"),
            ("expansive", "влажности"),
            ("competent", "без свай"),
        ]:
            with self.subTest(case=case):
                resp = self.api.post(
                    "/v1/assessments",
                    json=dict(
                        PROJECT,
                        site_soil="available",
                        ground_condition=case,
                        survey_ref="Проверка развилки",
                    ),
                ).json()
                plan = resp["decision"]["advice"]
                self.assertIn(word, str(plan))
                self.assertIn(case, [item["key"] for item in plan["design"]])
                self.assertTrue(
                    all(
                        x["recommendation"]
                        and x["reason"]
                        and x["action"]
                        and x["owner"]
                        and x["result"]
                        for x in plan["design"]
                    )
                )
                self.assertEqual(
                    plan["verdict"], "seismic" if case == "competent" else "complex"
                )
                self.assertNotRegex(
                    str(plan),
                    r"выборк|обуч|срез.*мод|неполн|сценар|незакрыт|порог проверки модели",
                )

    def test_project_specific_actions(self):
        for kind, rule, term, day, stage in [
            ("school", "R16", "школы", "2026-03-19", "R12"),
            ("hospital", "R04", "больница", "2026-03-20", "R07"),
            ("industrial", "R26", "производства", "2028-09-01", "R08"),
            ("other", "R27", "назначение", "2029-01-01", "R08"),
        ]:
            with self.subTest(kind=kind):
                r = self.api.post(
                    "/v1/assessments",
                    json=dict(
                        PROJECT,
                        building_type=kind,
                        as_of=day,
                        year=2030,
                        min_mw=10,
                        latitude=40.41,
                        longitude=-3.7,
                    ),
                )
                self.assertEqual(r.status_code, 201, r.text[:120])
                doc = r.json()
                a = doc["decision"]["advice"]
                self.assertIn(rule, [r["rule_id"] for r in doc["decision"]["hits"]])
                self.assertNotIn("escape", [x["key"] for x in a["design"]])
                self.assertEqual(a["stage_rule_id"], stage)
                self.assertIn(
                    "На 2030 год прогноз пока недоступен", str(a["limitations"])
                )
                self.assertIn("не найдено событий", str(a["limitations"]))
                self.assertNotIn("Вероятность Mw", str(a["warnings"]))
                self.assertTrue(
                    self.api.get(doc["report_url"]).content.startswith(b"%PDF-")
                )

    def test_e_maps(self):
        layer = self.api.post("/v1/map", json=dict(SITE, year=2026)).json()
        self.assertEqual(len(layer["features"]), 19)
        for f in layer["features"]:
            ring = f["geometry"]["coordinates"][0]
            self.assertEqual(ring[0], ring[-1])
        selection = dict(SITE, start_year=2021, end_year=2026)
        obs = self.api.post("/v1/epicenters?limit=3", json=selection).json()
        self.assertEqual(len(obs["features"]), 3)
        self.assertEqual(
            obs["total"],
            self.api.post("/v1/analytics", json=selection).json()["stats"]["count"],
        )
        empty = self.api.post(
            "/v1/assessments",
            json=dict(PROJECT, min_mw=10, year=2030, building_type="hospital"),
        ).json()
        self.assertIsNone(empty["stats"]["maximum"])
        self.assertIsNone(empty["forecast"])
        self.assertEqual(empty["strongest"], [])
        self.assertIsNone(empty["hazard_map"])
        self.assertEqual(
            self.api.get(f"/v1/assessments/{empty['id']}/hazard-map.png").status_code,
            404,
        )
        self.assertTrue(
            {"R04", "R06", "R15"} <= {r["rule_id"] for r in empty["decision"]["hits"]}
        )
        self.assertEqual(self.api.get(empty["report_url"]).status_code, 200)

    def test_f_import_preserves_annual_forecast(self):
        row = catalog.parse(SAMPLE, "geojson", "usgs")[0]
        area = dict(latitude=row[4], longitude=row[5])
        baseline = self.api.post("/v1/predict", json=dict(area, year=2026)).json()
        self.assertEqual(self.api.post("/v1/scenario", json=area).status_code, 404)
        initial = self.api.get("/health/ready").json()["catalog_revision"]
        self.assertEqual(self.upload(SAMPLE).json()["changed"], 1)
        self.assertEqual(self.upload(SAMPLE).json()["changed"], 0)
        info = self.api.get("/health/ready").json()
        self.assertGreater(info["catalog_revision"], initial)
        self.assertNotIn("scenario_revision", info)
        self.assertEqual(
            baseline, self.api.post("/v1/predict", json=dict(area, year=2026)).json()
        )

    def test_g_site_motion(self):
        state = self.api.get("/v1/collector").json()
        self.assertEqual(state["service"], "data-collector")
        self.assertEqual(state["sync_minutes"], 0)
        data = self.api.post(
            "/v1/tectonics", json=dict(SITE, include_itrf=False)
        ).json()
        self.assertEqual(data["plates"][0]["code"], "OK")
        self.assertEqual(data["boundary"]["pair"], "OK/PA")
        self.assertAlmostEqual(data["boundary"]["distance_km"], 182.889, places=2)
        self.assertAlmostEqual(data["boundary"]["relative_mm_year"], 81.8, places=1)
        self.assertEqual(data["gsrm"]["cell_id"], "831616fffffffff")
        self.assertEqual(len(data["vectors"]), 19)
        self.assertIsNone(data["itrf"])
        self.assertEqual(
            self.api.post("/v1/geocode", json={"query": "   "}).status_code, 422
        )

    def test_h_region(self):
        polygon = [
            [154.44580078125, 54.445688232379744],
            [160.48828125, 55.06710138865208],
            [162.24609375, 51.83645481521487],
            [154.3359375, 51.67319875727716],
        ]
        payload = dict(PROJECT, polygon=polygon, radius_km=1)
        doc = self.api.post("/v1/assessments", json=payload).json()
        self.assertEqual(doc["stats"]["area_type"], "polygon")
        self.assertEqual(doc["stats"]["count"], 1692)
        self.assertEqual(doc["hazard_map"]["intersecting"], 23)
        self.assertEqual(len(doc["strongest"]), 5)
        self.assertEqual(doc["strongest"][0]["magnitude"], doc["stats"]["maximum"])
        self.assertEqual(doc["project"]["polygon"], polygon)
        self.assertAlmostEqual(doc["forecast"]["values"]["p_m6"], 0.071425, places=5)
        self.assertEqual(doc["tectonics"]["boundary"]["segment"], 2772)
        self.assertTrue(self.api.get(doc["report_url"]).content.startswith(b"%PDF"))
        self.assertEqual(
            self.api.post(
                "/v1/analytics",
                json=dict(
                    SITE,
                    polygon=polygon,
                    radius_km=1000,
                    start_year=2021,
                    end_year=2026,
                ),
            ).json()["stats"]["count"],
            1692,
        )
        other = dict(latitude=35.68, longitude=139.69, polygon=polygon)
        self.assertEqual(self.api.post("/v1/analytics", json=other).status_code, 422)
        point = self.api.post("/v1/region-point", json=other).json()
        self.assertTrue(point.pop("moved"))
        self.assertEqual(
            self.api.post(
                "/v1/analytics", json=dict(**point, polygon=polygon)
            ).status_code,
            200,
        )
        crossed = [polygon[i] for i in [0, 2, 1, 3]]
        self.assertEqual(
            self.api.post(
                "/v1/region-point", json=dict(SITE, polygon=crossed)
            ).status_code,
            422,
        )

    def test_i_dateline(self):
        site = dict(
            longitude=-179.9,
            latitude=52.0,
            polygon=[[179, 51], [-179, 51], [-179, 53], [179, 53]],
        )
        self.assertFalse(self.api.post("/v1/region-point", json=site).json()["moved"])
        data = self.api.post("/v1/epicenters", json=site).json()
        self.assertGreater(data["total"], 0)
        for f in data["features"]:
            lon, lat = f["geometry"]["coordinates"]
            self.assertTrue(abs(lon) >= 179 and 51 <= lat <= 53)

        doc = self.api.post("/v1/assessments", json=dict(PROJECT, **site)).json()
        layer = self.api.get(doc["hazard_map"]["data_url"]).json()
        self.assertLess(len(layer["cells"]), 100)
        self.assertGreater(layer["valid"], 1)

    def test_map_snapshot(self):
        doc = self.api.post(
            "/v1/assessments", json=dict(PROJECT, radius_km=1000)
        ).json()
        summary = doc["hazard_map"]
        layer = self.api.get(summary["data_url"]).json()
        self.assertGreater(summary["intersecting"], 217)
        marker = next(c for c in layer["cells"] if c["id"] == summary["cell_id"])
        self.assertTrue(marker["inside"])
        self.assertGreaterEqual(len(marker["latlngs"]), 5)
        for lat, lon in marker["latlngs"]:
            self.assertLessEqual(abs(lat), 90)
            self.assertLessEqual(abs(lon), 180)
        self.assertEqual(marker["probability"], doc["forecast"]["values"]["p_m6"])
        values = [
            c["probability"]
            for c in layer["cells"]
            if c["inside"] and c["probability"] is not None
        ]
        self.assertEqual(
            (len(values), min(values), max(values)),
            (summary["valid"], summary["minimum"], summary["maximum"]),
        )
        unknown = [c for c in layer["cells"] if c["mc_status"] == "unknown"]
        self.assertTrue(unknown)
        self.assertTrue(all(c["probability"] is None for c in unknown))
        with Image.open(
            io.BytesIO(self.api.get(summary["image_url"]).content)
        ) as image:
            self.assertEqual(image.size, (1800, 1482))
            image.verify()

    def test_unverified_cell(self):
        doc = self.api.post(
            "/v1/assessments", json=dict(PROJECT, latitude=55, longitude=37)
        ).json()
        self.assertIsNone(doc["forecast"])
        self.assertIsNone(doc["hazard_map"])
        self.assertEqual(
            doc["decision"]["facts"]["forecast_state"], "insufficient_data"
        )

    def test_soil_decision(self):
        query = dict(latitude=53.04, longitude=158.31, include_soil=False)
        answer = self.api.post("/v1/soil", json=query).json()
        self.assertEqual(answer["usgs"]["status"], "local")
        self.assertEqual(answer["isric"]["data"]["profile"][-1]["sand"], 53.2)
        self.assertEqual(answer["vs30"], 290)
        payload = dict(PROJECT, **query, end_year=2025)
        doc = self.api.post("/v1/assessments", json=payload).json()
        self.assertEqual(doc["soil"], answer)
        self.assertEqual(doc["decision"]["status"], "review_required")
        self.assertTrue(
            {"R05", "R18", "R20", "R22"}
            <= {h["rule_id"] for h in doc["decision"]["hits"]}
        )
        self.assertEqual(
            self.api.get("/v1/assessments/" + doc["id"]).json()["soil"], answer
        )
        self.assertTrue(self.api.get(doc["report_url"]).content.startswith(b"%PDF-"))
        # Для проверки приоритета ввода используем число из второй реальной точки,
        # без утверждения о наличии фактического измерения на объекте.
        other = self.api.post(
            "/v1/soil", json=dict(query, latitude=53.15, longitude=158.5)
        ).json()
        opts = dict(payload, site_soil="available", survey_vs30=other["vs30"])
        self.assertEqual(self.api.post("/v1/assessments", json=opts).status_code, 422)
        supplied = self.api.post(
            "/v1/assessments",
            json=dict(opts, survey_ref="Проверка приоритета ввода USGS"),
        ).json()
        self.assertEqual(supplied["soil"]["vs30"], 400)
        self.assertEqual(supplied["soil"]["usgs"]["data"]["vs30"], 290)
        self.assertEqual(supplied["forecast"], doc["forecast"])
        self.assertEqual(supplied["decision"]["status"], "review_required")
        self.assertIn("R15", supplied["decision"]["review_rule_ids"])
        self.assertIn("R33", supplied["decision"]["gap_rule_ids"])
        self.assertIn("R21", {h["rule_id"] for h in supplied["decision"]["hits"]})
        self.assertTrue(
            self.api.get(supplied["report_url"]).content.startswith(b"%PDF-")
        )

    def test_japan_offline(self):
        for lat, lon in [
            (35.68, 139.69),
            (35.68696, 139.74946),
            (34.69, 135.5),
            (35.01, 135.77),
            (43.06, 141.35),
            (33.59, 130.4),
            (36.2048, 138.2529),
            (26.215, 127.68),
        ]:
            with self.subTest(lat=lat, lon=lon):
                r = self.api.post(
                    "/v1/soil",
                    json=dict(latitude=lat, longitude=lon, include_soil=False),
                )
                r.raise_for_status()
                result = r.json()
                self.assertEqual(result["basis"], "grid")
                self.assertGreater(result["vs30"], 0)
                self.assertEqual(result["usgs"]["status"], "local")
                self.assertEqual(result["isric"]["status"], "regional")
                self.assertEqual(result["texture"], "unknown")
        query = json.loads(
            (ROOT / "examples/project_japan.json").read_text(encoding="utf-8")
        )
        doc = self.api.post("/v1/assessments", json=query).json()
        self.assertAlmostEqual(doc["soil"]["vs30"], 255.7)
        self.assertEqual(doc["soil"]["isric"]["data"]["offset_km"], 15.78)
        self.assertNotIn("R22", {hit["rule_id"] for hit in doc["decision"]["hits"]})
        self.assertEqual(doc["stats"]["count"], 363)
        self.assertAlmostEqual(doc["forecast"]["values"]["p_m6"], 0.1608506676)

    def test_soil_world(self):
        for lat, lon in [
            (55.75, 37.61),
            (56.838, 60.605),
            (-33.86, 151.2),
            (40.71, -74),
            (-23.55, -46.63),
            (-1.28, 36.82),
            (40.41, -3.7),
        ]:
            with self.subTest(lat=lat, lon=lon):
                info = self.api.post(
                    "/v1/soil",
                    json=dict(latitude=lat, longitude=lon, include_soil=False),
                ).json()
                profile = info["isric"]["data"]
                self.assertEqual(profile["scope"], "regional")
                self.assertEqual(info["texture"], "unknown")
                self.assertLessEqual(profile["offset_km"], 30)
                self.assertEqual(len(profile["profile"]), 6)
                for r in profile["profile"]:
                    self.assertEqual(r["sand"] + r["silt"] + r["clay"], 100)
                    self.assertGreater(r["bdod"], 0)
        sea = self.api.post(
            "/v1/soil", json=dict(latitude=0, longitude=-140, include_soil=False)
        ).json()
        self.assertIsNone(sea["isric"]["data"])
        self.assertIsNone(sea["vs30"])

    def test_relief(self):
        tile = self.api.get("/v1/relief/8/227/100.jpg")
        self.assertEqual(tile.headers["content-type"], "image/jpeg")
        with Image.open(io.BytesIO(tile.content)) as im:
            self.assertEqual(im.size, (256, 256))
            self.assertGreater(len(set(im.get_flattened_data())), 100)
        for path in ["11/0/0", "4/16/0", "1/1/-1"]:
            self.assertEqual(
                self.api.get("/v1/relief/" + path + ".jpg").status_code, 404
            )

    def test_soil_missing(self):
        self.assertEqual(
            self.api.post("/v1/soil", json=dict(SITE, latitude=100)).status_code, 422
        )
        self.assertEqual(
            self.api.post("/v1/soil", json=dict(SITE, include_soil=False)).json()[
                "isric"
            ]["status"],
            "regional",
        )
        payload = dict(PROJECT, latitude=40.41, longitude=-3.7)
        doc = self.api.post("/v1/assessments", json=payload).json()
        self.assertIsNone(doc["soil"]["vs30"])
        self.assertIn("R17", {h["rule_id"] for h in doc["decision"]["hits"]})
        self.assertTrue(self.api.get(doc["report_url"]).content.startswith(b"%PDF-"))
        for v in [0, -5, True, 6001]:
            self.assertEqual(
                self.api.post(
                    "/v1/assessments",
                    json=dict(
                        payload,
                        site_soil="available",
                        survey_vs30=v,
                        survey_ref="Тест границ",
                    ),
                ).status_code,
                422,
            )

    def test_w_impact_comparison(self):
        def place(lat, lon, **opts):
            q = dict(
                PROJECT,
                latitude=lat,
                longitude=lon,
                include_soil=False,
                include_itrf=False,
            )
            req = self.api.post("/v1/assessments", json=dict(q, **opts))
            self.assertEqual(req.status_code, 201, req.text[:150])
            return req.json()

        def compare(*docs, code=200, report=False):
            url = "/v1/comparisons" + ("/report.pdf" if report else "")
            res = self.api.post(url, json={"ids": [d["id"] for d in docs]})
            self.assertEqual(res.status_code, code, res.content[:120])
            return res.content if report else res.json()

        tokyo = place(35.68, 139.69)
        chiba = place(35.6074, 140.1065)
        kawasaki = place(35.5308, 139.7029)
        mexico = place(19.44439, -99.13293)
        kam = place(53.037, 158.655)
        filtered = place(35.68, 139.69, min_mw=10, radius_km=10)
        self.assertEqual(filtered["stats"]["count"], 0)
        self.assertEqual(tokyo["impact"], filtered["impact"])
        self.assertEqual(tokyo["decision"], filtered["decision"])
        imp = tokyo["impact"]
        self.assertEqual(imp["status"], "available")
        self.assertEqual(imp["qualifying"], 7)
        self.assertAlmostEqual(imp["peaks"]["pga"], 0.081938810047, places=9)
        self.assertAlmostEqual(imp["peaks"]["sa02"], 0.191702652396, places=9)
        self.assertAlmostEqual(imp["peaks"]["sa1"], 0.041105509491, places=9)
        for e in imp["events"]:
            for v in e["values"].values():
                self.assertLess(0, v["low"])
                self.assertLess(v["low"], v["median"])
                self.assertLess(v["median"], v["high"])
        self.assertEqual(mexico["impact"]["status"], "no_speed")
        self.assertIsNone(mexico["impact"]["peaks"])
        for docs in ((chiba, tokyo, kawasaki), (kawasaki, chiba, tokyo)):
            data = compare(*docs)
            self.assertEqual(data["winner"], tokyo["id"])
            self.assertEqual(len(data["reasons"]), 2)
            self.assertIn("одну ячейку", data["note"])
        osaka = place(34.69, 135.5)
        blocked = compare(tokyo, osaka)
        self.assertIsNone(blocked["winner"])
        self.assertIn("сильные землетрясения", str(blocked["reasons"]))
        self.assertTrue(compare(tokyo, chiba, report=True).startswith(b"%PDF-"))
        self.assertIn("7,5", compare(tokyo, kam)["message"])
        self.assertIn(
            "протяжённого разрыва", str(kam["decision"]["advice"]["warnings"])
        )
        self.assertIn("surface_scenario", mexico["decision"]["suppress"])
        self.assertNotIn("surface_scenario", tokyo["decision"]["suppress"])
        self.assertIn("design_shaking", tokyo["decision"]["suppress"])
        # Регрессия для сохранённых данных с разными ограничениями и редакциями.
        from server.comparison import compare as saved_comparison

        self.assertIsNone(
            saved_comparison(
                [
                    tokyo,
                    dict(
                        chiba,
                        impact=dict(
                            chiba["impact"], revision=chiba["impact"]["revision"] + 1
                        ),
                    ),
                ]
            )["winner"]
        )
        with self.assertRaises(ValueError):
            saved_comparison([tokyo, {k: v for k, v in chiba.items() if k != "impact"}])
        restricted = place(
            35.6074,
            140.1065,
            design=dict(
                review="conditional",
                review_ref="Проверка контракта ввода",
                condition="Проверка ограничения",
            ),
        )
        self.assertIsNone(compare(tokyo, restricted)["winner"])
        self.assertIsNone(
            compare(tokyo, place(35.6074, 140.1065, as_of="2026-12-23"))["winner"]
        )
        self.assertIsNone(compare(tokyo, mexico)["winner"])
        self.assertIsNone(
            compare(tokyo, place(35.6074, 140.1065, building_type="mine"))["winner"]
        )
        for docs in [
            (tokyo,),
            (tokyo, filtered),
            (tokyo, tokyo),
            (tokyo, chiba, kawasaki, kam, mexico, filtered),
        ]:
            compare(*docs, code=422)
        self.assertEqual(
            self.api.post(
                "/v1/comparisons", json={"ids": [tokyo["id"], "0" * 32]}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.api.post(
                "/v1/assessments", json=dict(PROJECT, ground_condition="expansive")
            ).status_code,
            422,
        )

    def test_y_offline_collector(self):
        run.stop(self.children[1:2])
        self.assertEqual(self.api.get("/v1/collector").status_code, 503)
        self.assertEqual(
            self.api.post("/v1/geocode", json={"query": "Москва"}).status_code, 503
        )
        response = self.api.post(
            "/v1/assessments", json=dict(PROJECT, include_itrf=True)
        )
        self.assertEqual(response.status_code, 201)
        result = response.json()
        self.assertEqual(result["soil"]["usgs"]["status"], "unavailable")
        self.assertIsNone(result["soil"]["vs30"])
        self.assertEqual(result["tectonics"]["itrf_status"], "unavailable")
        self.assertTrue(result["tectonics"]["gsrm"])
        self.assertTrue(result["forecast"])
        self.assertEqual(self.api.get(result["report_url"]).status_code, 200)

    def test_z_worker_unavailable(self):
        saved = self.api.post("/v1/assessments", json=PROJECT).json()
        url = saved["hazard_map"]["image_url"]
        before = self.api.get(url).content
        run.stop(self.children[:1])
        self.assertEqual(self.api.get(url).content, before)
        self.assertEqual(self.api.get(saved["report_url"]).status_code, 200)
        self.assertEqual(self.api.get("/health/ready").status_code, 503)
        self.assertEqual(self.api.post("/v1/predict", json=SITE).status_code, 503)
        d = self.api.post("/v1/assessments", json=PROJECT).json()
        self.assertIsNone(d["forecast"])
        self.assertEqual(d["decision"]["facts"]["forecast_state"], "model_missing")
        self.assertIn(
            "Не удалось получить прогноз", str(d["decision"]["advice"]["limitations"])
        )
        self.assertIn("Нет применимого прогноза", str(d["decision"]["advice"]["site"]))
        self.assertEqual(self.api.get(d["report_url"]).status_code, 200)
