# Источники и повторная подготовка карт

Рабочие данные входят в архив. Сборка карт нужна только для их обновления. Команда `python -m tools.build_atlas КАТАЛОГ soil relief japan` принимает локальную папку исходников и список нужных слоёв. Вызывайте из корня проекта в отдельной копии. Команда перезаписывает выбранные ресурсы.

## Почвы

Источник — [ISRIC World Soil Information, SoilGrids](https://files.isric.org/soilgrids/latest/data_aggregated/5000m/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Нужны 24 растра TIFF. Файл `assets/soil_world.json` содержит имена и контрольные суммы. Для загрузки к корневому URL добавьте имя свойства и имя файла, например [песок, 0–5 см](https://files.isric.org/soilgrids/latest/data_aggregated/5000m/sand/sand_0-5cm_mean_5000.tif).

Слой `soil` объединяет блоки 2 × 2 исходных пикселей по 5 км. Доли вычислены по суммам валидных фракций. Допуск баланса исходных данных составляет 5 г/кг. Песок и пыль округлены до процента, глина равна остатку до 100 %. Плотность усреднена по тем же пикселям и округлена до 0,01 г/см³. Пустая ячейка отмечена кодом плотности 0. Данные не интерполируются через пропуски.

## Подложка и подписи

Использованы общедоступные материалы [Natural Earth](https://www.naturalearthdata.com/). Для слоя `relief` распакуйте в каталог исходников [рельеф](https://naturalearth.s3.amazonaws.com/50m_raster/NE2_50M_SR_W.zip), [сушу](https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip), [города](https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_populated_places.zip) и [границы стран](https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip). Сохраните путь `NE2_50M_SR_W/NE2_50M_SR_W.tif`. Подготовьте остальные файлы посредством GDAL в каталоге исходников

```bash
gdal_rasterize -burn 1 -init 0 -te -180 -90 180 90 -ts 21600 10800 -ot Byte -co COMPRESS=DEFLATE ne_10m_land.shp landmask.tif
ogr2ogr -f GeoJSON -select NAME_RU,NAME_EN,NAME,POP_MAX,ADM0NAME places.geojson ne_10m_populated_places.shp
ogr2ogr -f GeoJSON -select ADMIN -simplify 0.008 -lco COORDINATE_PRECISION=4 countries.geojson ne_10m_admin_0_countries.shp
```

В проекте изменены контраст рельефа и цвет воды, обобщены контуры, выбраны русские названия и упорядочены подписи. Тайл строится в проекции Web Mercator, печатная версия — в локальной азимутальной проекции. Для высоких широт используйте PNG и PDF.

## Сетки USGS ShakeMap для Японии

Для слоя `japan` скачайте только перечисленные ниже пары данных, каждую в файлы `<код>.xml` и `<код>.json` в отдельную папку. Скрипт использует поле SVEL, проверяет URL и сохраняет метаданные. При пересмотре продукта проверьте, что ссылка на grid.xml в JSON совпадает с выбранной версией. Для точного повтора исходный хеш XML хранится в поле sha256 метаданных NPZ.

| Продукт | Исходный XML | Описание события |
|---|---|---|
| us10004djn | [Сетка](https://earthquake.usgs.gov/product/shakemap/us10004djn/atlas/1594393087726/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us10004djn) |
| us1000eu1c | [Сетка](https://earthquake.usgs.gov/product/shakemap/us1000eu1c/atlas/1594396182548/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us1000eu1c) |
| us20005iis | [Сетка](https://earthquake.usgs.gov/product/shakemap/us20005iis/atlas/1594162257045/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us20005iis) |
| us6000h519 | [Сетка](https://earthquake.usgs.gov/product/shakemap/us6000h519/us/1652697689971/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us6000h519) |
| us6000kb3g | [Сетка](https://earthquake.usgs.gov/product/shakemap/us6000kb3g/us/1685114894950/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us6000kb3g) |
| us6000m0xl | [Сетка](https://earthquake.usgs.gov/product/shakemap/us6000m0xl/us/1710009202676/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us6000m0xl) |
| us6000nith | [Сетка](https://earthquake.usgs.gov/product/shakemap/us6000nith/us/1728405134665/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us6000nith) |
| us6000rtdt | [Сетка](https://earthquake.usgs.gov/product/shakemap/us6000rtdt/us/1772122474626/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us6000rtdt) |
| us7000jxag | [Сетка](https://earthquake.usgs.gov/product/shakemap/us7000jxag/us/1685224528186/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=us7000jxag) |
| usb000g5yg | [Сетка](https://earthquake.usgs.gov/product/shakemap/usb000g5yg/atlas/1594162446029/download/grid.xml) | [JSON](https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&eventid=usb000g5yg) |
