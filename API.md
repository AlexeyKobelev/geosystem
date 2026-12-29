# GeoSystem API - запросы и ответы

Базовый адрес - `http://127.0.0.1:8080`. Примеры получены на локальной базе с отключённой фоновой синхронизацией. Запрос `POST /v1/assessments` возвращает уникальный `id` для каждой оценки. Этот идентификатор используется в пути вместо `{key}` и в массиве `ids` для сравнения площадок.

[Состояние](#состояние-сервисов) · [Площадка](#площадка-и-карта) · [Прогноз](#землетрясения-и-прогноз) · [Оценка и сравнение](#оценка-площадок) · [Экспорт](#карты-графики-и-отчёты) · [Каталог](#обновление-каталога) · [Модели](#модели-и-правила) · [Ошибки](#примеры-ошибок)

## Состояние сервисов

### `GET /health/live` - Доступность API

```http
GET http://127.0.0.1:8080/health/live
```

Ответ `200 OK`

```json
{"alive": true}
```

### `GET /health/ready` - Готовность моделей и каталога

```http
GET http://127.0.0.1:8080/health/ready
```

Фрагмент ответа `200 OK`

```json
{
  "ready": true,
  "version": "4",
  "cells": 41162,
  "resolution": 3,
  "preloaded_year": 2026,
  "reference_checked": true,
  "catalog_revision": 1
}
```

### `GET /v1/collector` - Состояние сборщика данных

```http
GET http://127.0.0.1:8080/v1/collector
```

Ответ `200 OK`

```json
{"service": "data-collector", "ready": true, "revision": 1, "sync_minutes": 0}
```

## Площадка и карта

### `POST /v1/geocode` - Поиск координат по адресу

```http
POST http://127.0.0.1:8080/v1/geocode
Content-Type: application/json

{"query": "Екатеринбург"}
```

Фрагмент ответа `200 OK`

```json
{
  "items": [
    {
      "label": "Екатеринбург, Свердловская область, Россия",
      "latitude": 56.8382071,
      "longitude": 60.6007886,
      "kind": "city",
      "house_number": null
    }
  ],
  "source": "Photon / OpenStreetMap",
  "status": "updated"
}
```

### `POST /v1/region-point` - Проверка точки внутри контура

В каждой паре координат `polygon` первой идёт долгота, второй - широта.

```http
POST http://127.0.0.1:8080/v1/region-point
Content-Type: application/json

{
  "latitude": 35.68,
  "longitude": 139.69,
  "polygon": [
    [139.6, 35.6],
    [139.8, 35.6],
    [139.8, 35.75],
    [139.6, 35.75]
  ]
}
```

Ответ `200 OK`

```json
{"latitude": 35.68, "longitude": 139.69, "moved": false}
```

### `POST /v1/soil` - Грунты площадки

```http
POST http://127.0.0.1:8080/v1/soil
Content-Type: application/json

{"latitude": 35.68, "longitude": 139.69, "include_soil": false}
```

Фрагмент ответа `200 OK`

```json
{
  "latitude": 35.68,
  "longitude": 139.69,
  "vs30": 255.7,
  "basis_label": "По карте USGS",
  "band_label": "От 180 до 360 м/с, не включая 360",
  "isric": {
    "data": {
      "scope": "regional",
      "profile": [
        {
          "depth_cm": "0-5",
          "sand": 38,
          "silt": 35,
          "clay": 27,
          "bdod": 1.12
        }
      ]
    }
  }
}
```

### `POST /v1/tectonics` - Движение плит и ближайшая граница

```http
POST http://127.0.0.1:8080/v1/tectonics
Content-Type: application/json

{"latitude": 35.68, "longitude": 139.69, "include_itrf": false, "rings": 0}
```

Фрагмент ответа `200 OK`

```json
{
  "plates": [
    {
      "code": "OK",
      "name": "Охотская"
    }
  ],
  "boundary": {
    "pair": "OK-PS",
    "label": "Континентальный трансформный разлом",
    "distance_km": 84.822,
    "relative_mm_year": 35.7
  },
  "gsrm": {
    "speed_mm_year": 7.065,
    "azimuth_deg": 174.24
  },
  "itrf_status": "disabled"
}
```

### `GET /v1/relief/{z}/{x}/{y}.jpg` - Фрагмент карты рельефа

```http
GET http://127.0.0.1:8080/v1/relief/6/56/25.jpg
```

Ответ - заголовки файла

```http
HTTP/1.1 200 OK
Content-Type: image/jpeg
Content-Length: 11968
```

## Землетрясения и прогноз

### `GET /v1/events` - События из каталога USGS

```http
GET http://127.0.0.1:8080/v1/events?source=usgs&min_mag=6&limit=1&offset=0
```

Ответ `200 OK`

```json
[
  {
    "source": "usgs",
    "id": "us7000u727",
    "time": "2026-12-18T12:54:45.853000Z",
    "updated": "2026-12-19T15:39:51.008000Z",
    "latitude": 44.0264,
    "longitude": 147.6085,
    "depth": 79.744,
    "mag": 7.1,
    "mag_type": "mww",
    "mw": 7.1164,
    "cell_id": "832ea0fffffffff",
    "year": 2026
  }
]
```

### `POST /v1/analytics` - Статистика и график по годам

```http
POST http://127.0.0.1:8080/v1/analytics
Content-Type: application/json

{
  "latitude": 35.68,
  "longitude": 139.69,
  "radius_km": 200,
  "start_year": 2021,
  "end_year": 2026,
  "min_mw": 4.5
}
```

Фрагмент ответа `200 OK`

```json
{
  "stats": {
    "count": 485,
    "maximum": 6.233,
    "mean_depth": 56.09,
    "m6_count": 2,
    "open_years": [2026]
  },
  "charts": {
    "annual": {
      "data": [
        {
          "type": "bar",
          "x": ["2021", "2022", "2023", "2024", "2025", "2026*"],
          "y": [89, 78, 86, 89, 63, 80]
        }
      ]
    }
  }
}
```

### `POST /v1/epicenters` - Эпицентры в формате GeoJSON

```http
POST http://127.0.0.1:8080/v1/epicenters?limit=1&offset=0
Content-Type: application/json

{
  "latitude": 35.68,
  "longitude": 139.69,
  "radius_km": 200,
  "start_year": 2021,
  "end_year": 2026,
  "min_mw": 4.5
}
```

Ответ `200 OK`

```json
{
  "type": "FeatureCollection",
  "total": 485,
  "offset": 0,
  "features": [
    {
      "type": "Feature",
      "geometry": {
        "type": "Point",
        "coordinates": [140.1526, 35.9175]
      },
      "properties": {
        "year": 2026,
        "time": "2026-08-22T17:00:39.373000Z",
        "id": "us6000tmta",
        "source": "usgs",
        "depth": 61.0,
        "magnitude": 5.849,
        "cell_id": "832f5afffffffff",
        "distance_km": 49.3764991929
      }
    }
  ]
}
```

### `POST /v1/predict` - Годовой прогноз для ячейки участка

```http
POST http://127.0.0.1:8080/v1/predict
Content-Type: application/json

{"latitude": 35.68, "longitude": 139.69, "year": 2026}
```

Фрагмент ответа `200 OK`

```json
{
  "model": {
    "version": "4",
    "mode": "annual",
    "through": 2025
  },
  "values": {
    "cell_id": "832f5afffffffff",
    "year": 2026,
    "p_m45": 0.995298097933603,
    "p_m50": 0.876126962209539,
    "p_m52": 0.705419742813336,
    "p_m6": 0.160850667609902,
    "p_m7": 0.01908020741677,
    "m6_q50": 6.282191054578161
  }
}
```

### `POST /v1/map` - Карта вероятностей в формате GeoJSON

```http
POST http://127.0.0.1:8080/v1/map
Content-Type: application/json

{
  "latitude": 35.68,
  "longitude": 139.69,
  "year": 2026,
  "rings": 0,
  "threshold": "m6"
}
```

Ответ `200 OK`

```json
{
  "type": "FeatureCollection",
  "features": [
    {
      "type": "Feature",
      "id": "832f5afffffffff",
      "properties": {
        "cell_id": "832f5afffffffff",
        "year": 2026,
        "threshold": "m6",
        "probability": 0.16085066760990166,
        "priority": "priority",
        "mc_status": "estimated_below_threshold"
      },
      "geometry": {
        "type": "Polygon",
        "coordinates": [
          [
            [140.82779444306914, 35.67207187894373],
            [140.63868452912817, 36.278738617858245],
            [139.9482130546856, 36.44177765047696],
            [139.45842731845698, 36.0002947919918],
            [139.6535489098717, 35.399825444213576],
            [140.33257517368293, 35.23465175428624],
            [140.82779444306914, 35.67207187894373]
          ]
        ]
      }
    }
  ],
  "model": {
    "mode": "annual",
    "through": 2025,
    "version": "4"
  }
}
```

## Оценка площадок

### `POST /v1/assessments` - Первая площадка - Токио

```http
POST http://127.0.0.1:8080/v1/assessments
Content-Type: application/json

{
  "name": "Токио",
  "building_type": "residential",
  "latitude": 35.68,
  "longitude": 139.69,
  "year": 2026,
  "as_of": "2026-12-24",
  "radius_km": 200,
  "start_year": 2021,
  "end_year": 2026,
  "min_mw": 4.5
}
```

Фрагмент ответа `201 Created`

```json
{
  "id": "b0a877f780574ae3b79536c833a76756",
  "project": {
    "name": "Токио",
    "building_type": "residential"
  },
  "decision": {
    "status": "review_required",
    "advice": {
      "site": {
        "code": "seismic",
        "title": "Условный вариант по сейсмическим условиям"
      }
    }
  },
  "report_url": "/v1/assessments/b0a877f780574ae3b79536c833a76756/report.pdf"
}
```

### `POST /v1/assessments` - Вторая площадка - Тиба

```http
POST http://127.0.0.1:8080/v1/assessments
Content-Type: application/json

{
  "name": "Тиба",
  "building_type": "residential",
  "latitude": 35.6074,
  "longitude": 140.1065,
  "year": 2026,
  "as_of": "2026-12-24",
  "radius_km": 200,
  "start_year": 2021,
  "end_year": 2026,
  "min_mw": 4.5
}
```

Фрагмент ответа `201 Created`

```json
{
  "id": "e3fe52924e4147eb940e35b6a5dc9dab",
  "project": {
    "name": "Тиба",
    "building_type": "residential"
  },
  "report_url": "/v1/assessments/e3fe52924e4147eb940e35b6a5dc9dab/report.pdf"
}
```

### `GET /v1/assessments` - История оценок

```http
GET http://127.0.0.1:8080/v1/assessments?limit=2&offset=0
```

Ответ `200 OK`

```json
[
  {
    "id": "e3fe52924e4147eb940e35b6a5dc9dab",
    "created": "2026-12-29T19:06:46.035487Z",
    "name": "Тиба",
    "status": "review_required",
    "recommendation": "Условный вариант по сейсмическим условиям",
    "report_url": "/v1/assessments/e3fe52924e4147eb940e35b6a5dc9dab/report.pdf"
  },
  {
    "id": "b0a877f780574ae3b79536c833a76756",
    "created": "2026-12-29T19:06:45.413540Z",
    "name": "Токио",
    "status": "review_required",
    "recommendation": "Условный вариант по сейсмическим условиям",
    "report_url": "/v1/assessments/b0a877f780574ae3b79536c833a76756/report.pdf"
  }
]
```

### `GET /v1/assessments/{key}` - Сохранённая оценка и рекомендации

```http
GET http://127.0.0.1:8080/v1/assessments/b0a877f780574ae3b79536c833a76756
```

Фрагмент ответа `200 OK`

```json
{
  "id": "b0a877f780574ae3b79536c833a76756",
  "impact": {
    "method": "Kanno 2006 / GeoSystem 1",
    "peaks": {
      "pga": 0.08193881004700306,
      "sa02": 0.19170265239567635,
      "sa1": 0.041105509491444335
    }
  },
  "decision": {
    "advice": {
      "design": [
        {
          "title": "Каркас и передача нагрузок",
          "owner": "Конструктор",
          "result": "Схема несущих элементов, расчёт перемещений и узлов крепления фасада."
        }
      ]
    }
  },
  "hazard_map": {
    "image_url": "/v1/assessments/b0a877f780574ae3b79536c833a76756/hazard-map.png",
    "data_url": "/v1/assessments/b0a877f780574ae3b79536c833a76756/hazard-map.json"
  },
  "report_url": "/v1/assessments/b0a877f780574ae3b79536c833a76756/report.pdf"
}
```

### `POST /v1/comparisons` - Сравнение площадок

Поле `ids` содержит от двух до пяти разных идентификаторов оценок.

```http
POST http://127.0.0.1:8080/v1/comparisons
Content-Type: application/json

{"ids": ["b0a877f780574ae3b79536c833a76756", "e3fe52924e4147eb940e35b6a5dc9dab"]}
```

Фрагмент ответа `200 OK`

```json
{
  "rows": [
    {
      "id": "b0a877f780574ae3b79536c833a76756",
      "name": "Токио",
      "formatted": {
        "p6": "16,09 %",
        "pga": "0,0819 g",
        "sa02": "0,1917 g",
        "sa1": "0,0411 g"
      }
    },
    {
      "id": "e3fe52924e4147eb940e35b6a5dc9dab",
      "name": "Тиба",
      "formatted": {
        "p6": "16,09 %",
        "pga": "0,1862 g",
        "sa02": "0,4670 g",
        "sa1": "0,1151 g"
      }
    }
  ],
  "status": "preferred",
  "winner": "b0a877f780574ae3b79536c833a76756",
  "reasons": ["По сравнению с № 2 ниже PGA 0,0819 g против 0,1862 g, Sa (0,2 с) 0,1917 g против 0,4670 g, Sa (1,0 с) 0,0411 g против 0,1151 g."]
}
```

## Карты, графики и отчёты

### `GET /v1/assessments/{key}/hazard-map.json` - Данные карты сейсмической опасности

```http
GET http://127.0.0.1:8080/v1/assessments/b0a877f780574ae3b79536c833a76756/hazard-map.json
```

Фрагмент ответа `200 OK`

```json
{
  "year": 2026,
  "mw": 6.0,
  "resolution": 3,
  "cell_id": "832f5afffffffff",
  "intersecting": 19,
  "valid": 19,
  "missing": 0,
  "minimum": 0.010095762360472,
  "maximum": 0.226442465612201,
  "cells": [
    {
      "id": "832f5afffffffff",
      "probability": 0.160850667609902,
      "inside": true
    }
  ]
}
```

### `GET /v1/assessments/{key}/hazard-map.png` - Карта сейсмической опасности в PNG

```http
GET http://127.0.0.1:8080/v1/assessments/b0a877f780574ae3b79536c833a76756/hazard-map.png
```

Ответ - заголовки файла

```http
HTTP/1.1 200 OK
Content-Type: image/png
Content-Disposition: inline; filename="GeoSystem_b0a877f780574ae3b79536c833a76756_map.png"
Content-Length: 1310814
```

### `GET /v1/assessments/{key}/charts/{name}.png` - График в PNG

Параметр `name` принимает значения `annual`, `magnitude`, `depth` или `probability`.

```http
GET http://127.0.0.1:8080/v1/assessments/b0a877f780574ae3b79536c833a76756/charts/annual.png
```

Ответ - заголовки файла

```http
HTTP/1.1 200 OK
Content-Type: image/png
Content-Length: 31578
```

### `GET /v1/assessments/{key}/report.pdf` - Отчёт по одной площадке в PDF

```http
GET http://127.0.0.1:8080/v1/assessments/b0a877f780574ae3b79536c833a76756/report.pdf
```

Ответ - заголовки файла

```http
HTTP/1.1 200 OK
Content-Type: application/pdf
Content-Disposition: inline; filename="GeoSystem_b0a877f780574ae3b79536c833a76756.pdf"
Content-Length: 2419099
```

### `POST /v1/comparisons/report.pdf` - Отчёт о сравнении площадок в PDF

```http
POST http://127.0.0.1:8080/v1/comparisons/report.pdf
Content-Type: application/json

{"ids": ["b0a877f780574ae3b79536c833a76756", "e3fe52924e4147eb940e35b6a5dc9dab"]}
```

Ответ - заголовки файла

```http
HTTP/1.1 200 OK
Content-Type: application/pdf
Content-Disposition: attachment; filename="GeoSystem_Comparison.pdf"
Content-Length: 33931
```

## Обновление каталога

Если задан `ADMIN_KEY`, запросы загрузки и синхронизации передают ключ в заголовке `X-Admin-Key`.

### `POST /v1/events/upload` - Загрузка файла из каталога проекта

Запрос использует `multipart/form-data` с полем `file`. Допустимые форматы - CSV и GeoJSON.

```powershell
curl.exe -F "file=@examples/usgs.csv" http://127.0.0.1:8080/v1/events/upload
```

Ответ `200 OK`

```json
{
  "revision": 2,
  "created": "2026-12-29T19:06:46.677297Z",
  "source": "usgs",
  "origin": "file",
  "received": 5,
  "changed": 0,
  "unknown_mw": 0,
  "sha256": "6e6dc4bca9d6893634cbdb56d67a10791aa9b4ead465a44e778ceab69143ee2b"
}
```

### `GET /v1/events/imports` - Последняя запись в журнале импорта

```http
GET http://127.0.0.1:8080/v1/events/imports?limit=1
```

Фрагмент ответа `200 OK`

```json
{
  "closed": [],
  "imports": [
    {
      "revision": 2,
      "created": "2026-12-29T19:06:46.677297Z",
      "source": "usgs",
      "origin": "file",
      "received": 5,
      "changed": 0,
      "unknown_mw": 0,
      "sha256": "6e6dc4bca9d6893634cbdb56d67a10791aa9b4ead465a44e778ceab69143ee2b"
    }
  ]
}
```

### `POST /v1/events/sync` - Синхронизация с USGS за семь дней

```http
POST http://127.0.0.1:8080/v1/events/sync
Content-Type: application/json

{"source": "usgs", "days": 7}
```

Ответ `200 OK`

```json
{
  "revision": 3,
  "created": "2026-12-29T19:06:53.396537Z",
  "source": "usgs",
  "origin": "fdsn 2026-12-23..2026-12-30",
  "received": 139,
  "changed": 139,
  "unknown_mw": 6,
  "sha256": "7d55892d193ea90baf024c5473f82e4c05ce6b7e5b85f7121c62c1b5a910f7b1"
}
```

## Модели и правила

### `GET /v1/models` - Параметры модели и метрики

```http
GET http://127.0.0.1:8080/v1/models
```

Фрагмент ответа `200 OK`

```json
{
  "model": {
    "version": "4",
    "classifier": "History",
    "preloaded_year": 2026
  },
  "periods": {
    "test": [2021, 2024],
    "external": [2025, 2025]
  },
  "classification": [
    {
      "target": "m6",
      "split": "test",
      "AP": 0.1691830452702193,
      "ROC_AUC": 0.9724385929700924,
      "precision": 0.0473769068584893,
      "recall": 0.880184331797235
    }
  ]
}
```

### `GET /v1/rules` - Правила принятия решений

```http
GET http://127.0.0.1:8080/v1/rules
```

Фрагмент ответа `200 OK`

```json
{
  "version": "0.8.0",
  "state": "draft",
  "rules": [
    {
      "id": "R01",
      "when": {
        "hazard_layer": ["missing", "incompatible"]
      },
      "status": "needs_data",
      "action": "Подобрать нормативную карту, соответствующую координатам, показателю, горизонту и грунтовым условиям.",
      "reason": "Для площадки не подтверждена применимость карты сейсмического районирования.",
      "suppress": ["hazard_value", "zone_class"]
    }
  ]
}
```

## Примеры ошибок

### `POST /v1/events/sync` - Отсутствует обязательный ключ администратора

```http
POST http://127.0.0.1:8080/v1/events/sync
Content-Type: application/json

{"source": "usgs", "days": 7}
```

Ответ `403 Forbidden`

```json
{"detail": "Для обновления каталога нужен ключ администратора"}
```

### `GET /v1/assessments/{key}` - Оценка с указанным идентификатором отсутствует

```http
GET http://127.0.0.1:8080/v1/assessments/00000000000000000000000000000000
```

Ответ `404 Not Found`

```json
{"detail": "Оценка не найдена"}
```

### `POST /v1/predict` - Каталог за предыдущий год ещё не проверен

```http
POST http://127.0.0.1:8080/v1/predict
Content-Type: application/json

{"latitude": 35.68, "longitude": 139.69, "year": 2027}
```

Ответ `409 Conflict`

```json
{
  "detail": "Нет проверенного каталога за 2026 год. Последняя доступная оценка за 2026 год."
}
```

### `POST /v1/events/sync` - Источник EMSC не поддерживает параметр `days`

```http
POST http://127.0.0.1:8080/v1/events/sync
Content-Type: application/json

{"source": "emsc", "days": 7}
```

Ответ `422 Unprocessable Entity`

```json
{
  "detail": [
    {
      "field": "body",
      "message": "EMSC предоставляет отдельную ленту из последних 100 записей"
    }
  ]
}
```
