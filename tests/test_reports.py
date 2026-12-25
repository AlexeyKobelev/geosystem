"""Сверка направлений геотехнических рекомендаций с опубликованными заключениями.

Сведения извлечены вручную. Ссылки, разделы и пределы проверки приведены в IMPACT.md.
Каждый факт проверяется отдельно. Отсутствующие параметры участка не восстанавливаем.
"""

from types import SimpleNamespace
import unittest

from server import construction, rules

# Документ, наблюдение, категория ввода, правило, темы в рекомендациях специалистов.
CASES = (
    (
        "Geocon G1656-42-01, §3.2 → §5.4",
        "Рыхлые водонасыщенные пески в аллювии",
        "loose_wet",
        "R29",
        ("разжижение", "остаточные осадки", "статической осадкой"),
    ),
    (
        "Geocon G1656-42-01, §3.1",
        "Насыпь без подтверждения качества укладки",
        "fill",
        "R31",
        ("неравномерно", "замену", "уплотнение"),
    ),
    (
        "BSK G00000268, §10.1",
        "Набухание при изменении влажности по лабораторным испытаниям",
        "expansive",
        "R35",
        ("влажности", "замену", "под плитой"),
    ),
    (
        "San Bernardino 644-22021, с. 7–8",
        "Обнаружена существующая насыпь",
        "fill",
        "R31",
        ("замену", "уплотнение"),
    ),
)


class PublishedReports(unittest.TestCase):
    def test_geotechnical_recommendations(self):
        spec = rules.load_rules()
        for source, observation, condition, expected, terms in CASES:
            with self.subTest(source=source, observation=observation):
                # Только инженерно-геологическая часть. Не подставляем прогноз, Vs30,
                # координаты и свойства других мест вместо отсутствующих данных.
                facts = dict(ground_condition=condition, site_soil="available")
                applicable = [
                    r
                    for r in spec["rules"]
                    if set(r["when"]) <= facts.keys()
                    and rules.matches(r["when"], facts)
                ]
                ids = {r["id"] for r in applicable}
                self.assertEqual(ids, {expected})
                self.assertEqual(applicable[0]["status"], "review_required")
                self.assertEqual(
                    construction.classify_site(spec["advice"], ids)["code"],
                    "geotechnical",
                )
                key, action, reason = construction.surface(SimpleNamespace(**facts), {})
                self.assertEqual(key, condition)
                recommendation = construction.compose(
                    key, construction.soil_context(key, {}), action, reason
                )
                for term in terms:
                    self.assertIn(term, recommendation.lower())
                if condition != "loose_wet":
                    self.assertNotIn("разжиж", recommendation.lower())
                self.assertNotIn("можно строить", recommendation.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
