"""Проверка по исходным файлам USGS и ISRIC из комплекта, без сети."""

import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import catalog, soil, soil_sources as sources
from server.contracts import SoilRequest
from server.sources import SourceError

FIXTURES = Path(__file__).parent / "fixtures"
POINT = SoilRequest(latitude=53.15, longitude=158.5)


class SoilTests(unittest.TestCase):
    def test_svel_product(self):
        stored = sources.local("usgs", POINT)
        raw = gzip.decompress((FIXTURES / "shakemap.xml.gz").read_bytes())
        parsed = sources.parse_shakemap(raw, stored["url"])
        node = sources.sample_grid(parsed, POINT)
        self.assertEqual(stored["sha256"], node["sha256"])
        self.assertEqual(node["vs30"], 400)
        self.assertEqual(node["window"][5][5], node["vs30"])
        self.assertAlmostEqual(node["offset_km"], 0.481, places=3)
        self.assertIsNone(
            sources.sample_grid(parsed, SoilRequest(latitude=35, longitude=140))
        )
        with self.assertRaises(ValueError):
            sources.parse_shakemap(raw[:3000], stored["url"])

    def test_isric_consistency(self):
        response = json.loads((FIXTURES / "soilgrids.json").read_text(encoding="utf-8"))
        rest = sources.parse_profile(response, POINT)["profile"]
        self.assertEqual(rest, sources.local("isric", POINT)["profile"])
        self.assertEqual(len(rest), 6)
        self.assertEqual(rest[0]["clay"], 16.5)
        self.assertEqual(rest[-1]["bdod"], 1.30)
        with self.assertRaises(ValueError):
            sources.parse_profile(
                response, SoilRequest(latitude=53.04, longitude=158.31)
            )
        empty = json.loads(
            (FIXTURES / "soilgrids_empty.json").read_text(encoding="utf-8")
        )
        self.assertIsNone(
            sources.parse_profile(
                empty, SoilRequest(latitude=53.037, longitude=158.655)
            )
        )

    def test_sources_down(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(catalog, "DB", Path(tmp) / "test.db"),
            patch.object(sources, "get", side_effect=SourceError("Сеть отключена")),
        ):
            catalog.init()
            data = sources.collect(POINT)
            self.assertEqual(data["usgs"]["status"], "fallback")
            self.assertEqual(data["isric"]["status"], "fallback")
            self.assertEqual(soil.describe(POINT, data)["vs30"], 400)
            data["usgs"]["status"] = "stale"
            data["isric"]["status"] = "stale"
            self.assertIsNone(soil.describe(POINT, data)["vs30"])
            self.assertEqual(soil.describe(POINT, data)["texture"], "unknown")

    def test_empty_services_in_japan(self):
        tokyo = SoilRequest(latitude=35.68, longitude=139.69, include_soil=True)
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(catalog, "DB", Path(tmp) / "test.db"),
            patch.object(sources, "cached", return_value=(None, "updated")),
        ):
            info = soil.describe(tokyo, sources.collect(tokyo))
            self.assertEqual(info["vs30"], 255.7)
            self.assertEqual(info["usgs"]["status"], "fallback")
            self.assertEqual(info["isric"]["status"], "regional")
            self.assertEqual(info["texture"], "unknown")

    def test_intervals(self):
        self.assertEqual(
            [soil.band(v) for v in (None, 179.99, 180, 359.99, 360)],
            ["unknown", "low", "middle", "middle", "upper"],
        )
