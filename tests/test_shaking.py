"""Численная проверка ветвей Kanno 2006 с записями исходного каталога."""

import math
import unittest

from server import analysis, shaking


class Attenuation(unittest.TestCase):
    def test_published_equations(self):
        # Скорости из узлов карты USGS для Петропавловска-Камчатского и Токио.
        # Контрольный расчёт в линейной шкале. Независим от таблиц в shaking.py.
        events = analysis.history()
        for lat, lon, speed, year, x, y, depth, coeffs in [
            (
                53.037,
                158.655,
                510.0,
                2024,
                52.88,
                160.13,
                30.0,
                [
                    (0.556, -0.00307, 0.256, 0.00547, 0.366),
                    (0.535, -0.00339, 0.761, 0.00525, 0.401),
                    (0.710, -0.000878, -1.040, 0.00208, 0.406),
                ],
            ),
            (
                35.68,
                139.69,
                255.7,
                2021,
                35.58,
                140.07,
                62.0,
                [
                    (0.409, -0.00389, 1.56, 0, 0.397),
                    (0.401, -0.00422, 2.02, 0, 0.438),
                    (0.574, -0.00223, 0.0794, 0, 0.405),
                ],
            ),
        ]:
            row = events.loc[
                (events.year == year)
                & (events.latitude == x)
                & (events.longitude == y)
                & (events.depth == depth)
            ]
            self.assertEqual(len(row), 1)
            mw = float(row.magnitude.iloc[0])
            r = math.radians
            epicentral = 6371 * math.acos(
                math.sin(r(lat)) * math.sin(r(x))
                + math.cos(r(lat)) * math.cos(r(x)) * math.cos(r(lon - y))
            )
            distance = math.hypot(epicentral, depth)
            result = shaking.response(mw, depth, distance, speed)
            for (key, p, q), (a, b, c, d, sigma) in zip(
                [
                    ("pga", -0.5514, 1.349),
                    ("sa02", -0.6831, 1.647),
                    ("sa1", -0.9264, 2.322),
                ],
                coeffs,
            ):
                expected = (
                    10 ** (c + a * mw + b * distance + q)
                    * speed**p
                    / (distance + d * 10 ** (mw / 2))
                    / 980.665
                )
                for field, k in (("low", -1), ("median", 0), ("high", 1)):
                    self.assertAlmostEqual(
                        result[key][field], expected * 10 ** (k * sigma), places=11
                    )
