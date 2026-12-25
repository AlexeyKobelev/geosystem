'use strict';
// Подложка и геометрия доступны без подключения к внешним серверам.
function scaleBar(target) {
  const bar = L.control.scale({ position: 'bottomleft', imperial: false });
  bar.addTo(target);
  const localize = () => {
    const el = bar.getContainer().firstElementChild;
    el.textContent = el.textContent.replace(' km', ' км').replace(' m', ' м');
  };
  target.on('move', localize);
  target.whenReady(localize);
}
function reliefLayer() {
  return L.tileLayer('/v1/relief/{z}/{x}/{y}.jpg', {
    maxNativeZoom: 10,
    maxZoom: 19,
    pane: 'base',
    attribution: 'Natural Earth',
  });
}
let waitingMap;
let resultMap,
  zoneGroup,
  extras,
  mainZones,
  resultStreets,
  resultLabels,
  mapGeneration = 0;
function clearZones() {
  mapGeneration++;
  waitingMap = null;
  $('zoneLegend').replaceChildren();
  mainZones?.clearLayers();
  zoneGroup?.clearLayers();
  extras?.clearLayers();
  $('zoneToggle').hidden = true;
}
function ensureMap() {
  if (resultMap) return;
  resultMap = L.map('resultMap', {
    minZoom: 2,
    maxZoom: 19,
    zoomSnap: 0.25,
    zoomControl: false,
    scrollWheelZoom: true,
  });
  L.control
    .zoom({ position: 'topright', zoomInTitle: 'Приблизить', zoomOutTitle: 'Отдалить' })
    .addTo(resultMap);
  scaleBar(resultMap);
  resultMap.attributionControl.setPrefix('Leaflet');
  for (const [name, z] of [
    ['base', 180],
    ['labels', 430],
  ]) {
    const pane = resultMap.createPane(name);
    pane.style.zIndex = z;
    pane.style.pointerEvents = 'none';
  }
  reliefLayer().addTo(resultMap);
  resultLabels = L.layerGroup().addTo(resultMap);
  resultMap.on('moveend', refreshLabels);
  resultStreets = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  });
  // Подложка загружается один раз после выбора масштаба. При сбое
  // оставляем местную карту и повторяем попытку при следующей оценке.
  resultStreets.on('tileerror', () => {
    if (!resultMap.hasLayer(resultStreets)) return;
    resultStreets.remove();
    refreshLabels();
    warn('mapNotice', 'Улицы недоступны. На карте остался локальный рельеф.');
  });
  const pane = map.createPane('hazardZones');
  pane.style.zIndex = 210;
  pane.style.pointerEvents = 'none';
  mainZones = L.featureGroup().addTo(map);
  layerActions.showZones = () =>
    layerEnabled('showZones') ? mainZones.addTo(map) : mainZones.remove();
  zoneGroup = L.featureGroup().addTo(resultMap);
  extras = L.layerGroup().addTo(resultMap);
  $('transparency').oninput = updateTransparency;
  new ResizeObserver(() => {
    if ($('resultMap').clientWidth)
      resultMap.invalidateSize({ animate: false, debounceMoveend: true });
  }).observe($('resultMap'));
}
function refreshLabels() {
  if (!resultLabels || !resultMap.getZoom()) return;
  resultLabels.clearLayers();
  if (!resultMap.hasLayer(resultStreets)) cityLabels(resultMap, resultLabels);
}
function updateTransparency() {
  const amount = Number($('transparency').value);
  $('transparencyValue').textContent = amount + ' %';
  for (const g of [mainZones, zoneGroup])
    g.setStyle({ fillOpacity: 1 - amount / 100, opacity: Math.min(0.86, (100 - amount) / 55) });
}
function zoneColor(grid, p) {
  if (p == null) return grid.missing_color;
  return grid.colors[grid.bins.slice(1, -1).filter((bound) => p >= bound).length];
}
function drawLegend(grid) {
  $('zoneLegend').replaceChildren();
  const labels = [
    '< 0,1 %',
    '0,1–1 %',
    '1–5 %',
    '5–10 %',
    '10–20 %',
    '20–40 %',
    '≥ 40 %',
    'Нет оценки',
  ];
  [...grid.colors, grid.missing_color].forEach((color, index) => {
    const item = elem('span', labels[index]),
      dot = elem('i', '');
    dot.style.backgroundColor = color;
    item.prepend(dot);
    $('zoneLegend').append(item);
  });
}
function displayZones(grid, project) {
  ensureMap();
  resultMap.invalidateSize();
  const point = [project.latitude, project.longitude],
    pick = $('pickCell');
  const outline = { color: 'var(--boundary)', fill: false, weight: 2.5, interactive: false };
  const boundary = project.polygon
    ? L.polygon(
        project.polygon.map(([lon, lat]) => [lat, relative(lon, project.longitude)]),
        outline,
      )
    : L.circle(point, { ...outline, radius: project.radius_km * 1000 });
  boundary.addTo(extras);
  L.circleMarker(point, {
    radius: 8,
    weight: 3,
    fillOpacity: 1,
    fillColor: '#102e45',
    color: 'white',
    interactive: false,
  }).addTo(extras);
  const items = new Map();
  let selected;
  function select(id, pan) {
    const item = items.get(id);
    selected?.setStyle({ weight: 1, color: '#fff' });
    selected = item.shape;
    selected.setStyle({ weight: 3, color: 'var(--outline)' }).bringToFront();
    extras.eachLayer((x) => x.bringToFront());
    pick.value = id;
    $('cellValue').textContent = item.scope + ' · ' + probabilityLabel(item.cell.probability);
    $('zoneId').textContent = 'Код ячейки H3 · ' + id;
    if (pan) resultMap.panTo(item.shape.getBounds().getCenter());
  }
  const order = [...grid.cells].sort(
    (a, b) =>
      Number(b.id === grid.cell_id) - Number(a.id === grid.cell_id) ||
      Number(b.inside) - Number(a.inside) ||
      (b.probability ?? -1) - (a.probability ?? -1),
  );
  for (const [i, cell] of order.entries()) {
    const points = cell.latlngs.map(([lat, lon]) => [lat, relative(lon, project.longitude)]);
    const options = { weight: 1, color: '#fff', fillColor: zoneColor(grid, cell.probability) };
    const scope = i === 0 ? 'Участок' : cell.inside ? 'В районе' : 'Вне района';
    const name = scope + ' · ' + probabilityLabel(cell.probability);
    const shape = L.polygon(points, options).addTo(zoneGroup);
    shape.bindTooltip(name, { sticky: true }).on('click', () => select(cell.id, false));
    L.polygon(points, { ...options, pane: 'hazardZones', interactive: false }).addTo(mainZones);
    items.set(cell.id, { shape, cell, scope });
    pick.add(new Option(i + 1 + '. ' + name, cell.id));
  }
  $('zoneToggle').hidden = false;
  layerActions.showZones();
  updateTransparency();
  drawLegend(grid);
  const reset = () => {
    const bounds = (
      project.polygon ? boundary.getBounds() : L.latLng(point).toBounds(project.radius_km * 2000)
    ).extend(items.get(grid.cell_id).shape.getBounds());
    resultMap.fitBounds(bounds, { padding: [34, 34], maxZoom: 8, animate: false });
    select(grid.cell_id, false);
    refreshLabels();
  };
  $('resetMap').onclick = reset;
  pick.onchange = () => select(pick.value, true);
  reset();
  if (!resultMap.hasLayer(resultStreets)) resultStreets.addTo(resultMap);
  refreshLabels();
}
// Если пользователь уже раскрыл график, не строим карту в контейнере 0 × 0.
function showHazardMap() {
  if (!$('resultMap').clientWidth) return;
  if (!waitingMap) {
    resultMap?.invalidateSize({ animate: false });
    return;
  }
  const { grid, project } = waitingMap;
  waitingMap = null;
  displayZones(grid, project);
  $('inspector').hidden = false;
  $('resetMap').disabled = $('transparency').disabled = false;
  $('resultMap').style.visibility = '';
  $('mapLoading').hidden = true;
  warn(
    'mapNotice',
    Math.abs(project.latitude) > 85 ? 'Для полярной области откройте PNG или PDF.' : '',
  );
}
async function renderHazard(d) {
  clearZones();
  const gen = mapGeneration,
    m = d.hazard_map;
  $('pickCell').replaceChildren();
  $('resetMap').disabled = $('transparency').disabled = true;
  $('resultMap').style.visibility = 'hidden';
  $('inspector').hidden = true;
  $('hazard').hidden = !m;
  $('noMap').hidden = !!m;
  if (!m) {
    $('noMap').textContent = d.forecast
      ? 'Для этой оценки карта не сохранена. Выполните новый расчёт.'
      : 'Для участка нет годового прогноза. Карта вероятностей недоступна.';
    return;
  }
  $('downloadMap').href = $('openMap').href = m.image_url;
  $('downloadMap').download = 'GeoSystem_' + d.id.slice(0, 12) + '_map.png';
  $('siteProbability').textContent = probabilityLabel(d.forecast.values.p_m6);
  $('hazardPeriod').textContent = 'Хотя бы одно событие Mw ≥ 6 за ' + m.year + ' год.';
  $('hazardRange').textContent = probabilityLabel(m.minimum) + ' – ' + probabilityLabel(m.maximum);
  $('hazardCoverage').textContent =
    'Оценено ' + m.valid + ' из ' + m.intersecting + ' ячеек в границах района.';
  $('mapFallback').hidden = true;
  $('mapLoading').hidden = false;
  warn('mapNotice', '');
  try {
    const grid = await request(m.data_url);
    if (gen !== mapGeneration) return;
    waitingMap = { grid, project: d.project };
    showHazardMap();
  } catch (e) {
    if (gen === mapGeneration) {
      $('mapFallback').src = m.image_url;
      $('mapFallback').hidden = false;
      $('mapLoading').hidden = true;
      warn('mapNotice', 'Интерактивная карта недоступна. Показан снимок из отчёта.', true);
    }
    console.error(e);
  }
}
