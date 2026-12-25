from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .sources import today


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Site(Strict):
    latitude: float = Field(ge=-90, le=90, examples=[53.037])
    longitude: float = Field(ge=-180, le=180, examples=[158.655])


class Forecast(Site):
    year: int = Field(default_factory=lambda: today().year, ge=2026, le=2100)


class Area(Forecast):
    rings: int = Field(default=2, ge=0, le=8)
    threshold: Literal["m45", "m50", "m52", "m6", "m7"] = "m6"


class Selection(Site):
    polygon: list[tuple[float, float]] | None = Field(
        default=None,
        min_length=3,
        max_length=100,
        description="Вершины контура [долгота, широта]. При заданном контуре радиус игнорируется.",
    )

    def geometry(self):
        from shapely import Polygon

        if not self.polygon:
            return None
        return Polygon(
            [
                (self.longitude + (x - self.longitude + 180) % 360 - 180, y)
                for x, y in self.polygon
            ]
        )

    @model_validator(mode="after")
    def check_geometry(self):
        from shapely import Point

        if self.polygon:
            if any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in self.polygon):
                raise ValueError("Укажите вершины в порядке долгота, широта")
            shape = self.geometry()
            if not shape.is_valid or shape.area <= 0:
                raise ValueError("Нарисуйте контур без самопересечений")
            if not shape.covers(Point(self.longitude, self.latitude)):
                raise ValueError("Укажите площадку внутри контура")
            if (
                shape.bounds[2] - shape.bounds[0] > 60
                or shape.bounds[3] - shape.bounds[1] > 30
            ):
                raise ValueError("Ограничьте район 60° по долготе и 30° по широте")
        return self

    radius_km: float = Field(default=200, ge=1, le=1000)
    start_year: int = Field(default=2021, ge=1904)
    end_year: int = Field(default_factory=lambda: today().year, ge=1904)
    min_mw: float = Field(default=4.5, ge=4, le=10)

    @model_validator(mode="after")
    def calendar(self):
        if (
            not self.start_year <= self.end_year <= today().year
            or self.end_year - self.start_year >= 30
        ):
            raise ValueError(
                "Укажите от 1 до 30 лет наблюдений до текущего года включительно"
            )
        return self


class ReportArea(Selection):
    year: int = Field(ge=2026, le=2100)


class SoilRequest(Site):
    include_soil: bool = Field(
        default=True, description="Разрешить обращение к USGS и ISRIC по координатам"
    )


class Design(Strict):
    """Только сведения из документов именно по рассматриваемому проекту."""

    foundation: Literal[
        "unknown", "slab", "strip", "driven", "bored", "micro", "other"
    ] = "unknown"
    excavation_m: float | None = Field(
        default=None, strict=True, ge=0, le=1000, multiple_of=0.001
    )
    foundation_ref: str | None = Field(
        default=None, max_length=120, pattern=r"^[^\x00-\x1f]+$"
    )
    special_ref: str | None = Field(
        default=None, max_length=120, pattern=r"^[^\x00-\x1f]+$"
    )
    seismic_ref: str | None = Field(
        default=None, max_length=120, pattern=r"^[^\x00-\x1f]+$"
    )
    escape_ref: str | None = Field(
        default=None, max_length=120, pattern=r"^[^\x00-\x1f]+$"
    )
    utilities_ref: str | None = Field(
        default=None, max_length=120, pattern=r"^[^\x00-\x1f]+$"
    )
    review: Literal["pending", "prohibited", "conditional", "approved"] = "pending"
    review_ref: str | None = Field(
        default=None, max_length=120, pattern=r"^[^\x00-\x1f]+$"
    )
    condition: str | None = Field(
        default=None, max_length=240, pattern=r"^[^\x00-\x1f]+$"
    )

    @model_validator(mode="after")
    def evidence(self):
        for key in (
            "foundation_ref",
            "seismic_ref",
            "special_ref",
            "escape_ref",
            "utilities_ref",
            "review_ref",
            "condition",
        ):
            value = getattr(self, key)
            if value is not None:
                if not value.strip():
                    raise ValueError("Укажите документ или оставьте поле пустым")
                setattr(self, key, value.strip())
        if (self.review != "pending") != bool(self.review_ref):
            raise ValueError("Для заключения укажите статус и реквизиты документа")
        if (self.review in ("prohibited", "conditional")) != bool(self.condition):
            raise ValueError("Укажите причину запрета или условие из заключения")
        if not self.foundation_ref and (
            self.excavation_m is not None or self.foundation != "unknown"
        ):
            raise ValueError(
                "Для глубины и типа фундамента укажите лист утверждённого проекта"
            )
        return self


class Assessment(Selection):
    design: Design = Field(default_factory=Design)
    ground_condition: Literal[
        "unknown", "competent", "weak", "loose_wet", "fill", "expansive"
    ] = "unknown"
    include_soil: bool = Field(
        default=False, description="Разрешить передачу координат в USGS и ISRIC"
    )
    zoning_review: Literal[
        "missing", "incompatible", "unclassified", "standard_review", "enhanced_review"
    ] = Field(
        default="missing",
        description="Вывод специалиста о применимости карты для этой площадки",
    )
    zoning_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=140,
        pattern=r"^[^\x00-\x1f]+$",
        description="Документ, версия и основание оценки районирования",
    )
    survey_vs30: float | None = Field(
        default=None, strict=True, gt=0, le=6000, description="Vs30 из изысканий, м/с"
    )
    survey_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=96,
        pattern=r"^[^\x00-\x1f]+$",
        description="Номер или обозначение документа с измерением",
    )
    include_itrf: bool = False
    address: str | None = Field(
        default=None, max_length=340, pattern=r"^[^\x00-\x1f]*$"
    )
    name: str = Field(
        min_length=1,
        max_length=96,
        pattern=r"^[^\x00-\x1f]+$",
        examples=["Площадка на Камчатке"],
    )
    building_type: Literal[
        "residential", "hospital", "school", "industrial", "mine", "other"
    ]
    start_date: date | None = None
    handover_date: date | None = None
    as_of: date = Field(
        default_factory=today,
        description="Календарная дата для определения стадии проекта",
    )
    site_soil: Literal["available", "missing"] = "missing"
    year: int = Field(
        default_factory=lambda: today().year,
        ge=2026,
        le=2100,
        description="Календарный год оценки v4",
    )

    @model_validator(mode="after")
    def dates(self):
        if self.zoning_ref is not None:
            self.zoning_ref = self.zoning_ref.strip()
            if not self.zoning_ref or self.zoning_review == "missing":
                raise ValueError(
                    "Укажите вывод по районированию вместе с обозначением документа"
                )
        elif self.zoning_review != "missing":
            raise ValueError("Для вывода по районированию укажите документ и основание")
        supplied = self.survey_vs30 is not None or self.ground_condition != "unknown"
        if supplied or self.survey_ref is not None:
            if self.site_soil != "available" or not (self.survey_ref or "").strip():
                raise ValueError("Для данных изысканий укажите наличие и номер отчёта")
            self.survey_ref = self.survey_ref.strip()
        if (self.start_date is None) != (self.handover_date is None):
            raise ValueError("Укажите обе плановые даты или оставьте обе пустыми")
        if not self.name.strip() or (
            self.start_date and self.handover_date < self.start_date
        ):
            raise ValueError("Проверьте название и порядок дат строительства и сдачи")
        return self


class Sync(Strict):
    source: Literal["usgs", "emsc"] = "usgs"
    days: int = Field(default=7, ge=1, le=31)
    month: str | None = Field(
        default=None, pattern=r"^(202[6-9]|20[3-9][0-9])-(0[1-9]|1[0-2])$"
    )

    @model_validator(mode="after")
    def emsc_latest(self):
        if self.source == "emsc" and (self.month or "days" in self.model_fields_set):
            raise ValueError(
                "EMSC предоставляет отдельную ленту из последних 100 записей"
            )
        return self


class Address(Strict):
    query: str = Field(min_length=3, max_length=180, pattern=r"^[^\x00-\x1f]+$")

    @model_validator(mode="after")
    def length(self):
        if len(self.query.strip()) < 3:
            raise ValueError("Введите адрес длиной от трёх символов")
        return self


class TectonicRequest(Site):
    include_itrf: bool = True
    rings: int = Field(default=2, ge=0, le=8)


class DrawnArea(Site):
    polygon: list[tuple[float, float]] = Field(min_length=3, max_length=100)

    def choose(self):
        from shapely import Point, Polygon

        if any(not (-180 <= x <= 180 and -85 <= y <= 85) for x, y in self.polygon):
            raise ValueError("Вершины выходят за пределы карты")
        ref = self.polygon[0][0]
        area = Polygon(
            [(ref + (x - ref + 180) % 360 - 180, y) for x, y in self.polygon]
        )
        if not area.is_valid or area.area <= 0:
            raise ValueError("Проверьте контур. Линии не должны пересекаться.")
        if area.bounds[2] - area.bounds[0] > 60 or area.bounds[3] - area.bounds[1] > 30:
            raise ValueError("Выберите район меньшего размера")
        point = Point(ref + (self.longitude - ref + 180) % 360 - 180, self.latitude)
        moved = not area.covers(point)
        if moved:
            point = area.representative_point()
        return dict(
            latitude=point.y, longitude=(point.x + 180) % 360 - 180, moved=moved
        )


class Comparison(Strict):
    ids: list[str] = Field(
        min_length=2, max_length=5, description="Идентификаторы сохранённых оценок"
    )

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.ids)) != len(self.ids) or any(
            len(s) != 32 or any(ch not in "0123456789abcdef" for ch in s)
            for s in self.ids
        ):
            raise ValueError("Выберите от двух до пяти разных оценок")
        return self
