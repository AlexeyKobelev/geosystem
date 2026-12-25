'use strict';
let desk;
const $ = (id) => document.getElementById(id);
const fmt = (n, d = 2) =>
  n == null ? '—' : Number(n).toLocaleString('ru-RU', { maximumFractionDigits: d });
const elem = (tag, text) => {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
};
const warn = (id, message, bad = false) => {
  $(id).textContent = message;
  $(id).classList.toggle('alert', bad);
};
function cards(id, rows) {
  $(id).replaceChildren(
    ...rows.map(([title, value, unit]) => {
      const wrap = document.createElement('div');
      wrap.append(elem('small', title), elem('b', value), elem('small', unit));
      return wrap;
    }),
  );
}
async function request(path, body, admin = false) {
  const headers = {};
  if (admin && $('key').value) headers['X-Admin-Key'] = $('key').value;
  if (body && !(body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(body);
  }
  const r = await fetch(path, { method: body ? 'POST' : 'GET', headers, body });
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    throw Error(
      Array.isArray(detail)
        ? detail.map((t) => t.message || t.msg).join(' · ')
        : detail || 'Сервис временно недоступен',
    );
  }
  return r.json();
}
const post = (path, body, admin = false) => request('/v1/' + path, body, admin);
const project = $('project'),
  fields = project.elements;
const localToday = new Date();
fields.as_of.defaultValue = new Date(localToday.getTime() - localToday.getTimezoneOffset() * 60000)
  .toISOString()
  .slice(0, 10);
// При открытии ссылки читаем только координаты. Форма и отчёт остаются за пользователем.
function initialPoint(hash) {
  const match = /^#point=(-?\d{1,2}(?:\.\d{1,7})?),(-?\d{1,3}(?:\.\d{1,7})?)$/.exec(hash);
  if (match && Math.abs(+match[1]) <= 90 && Math.abs(+match[2]) <= 180)
    return { latitude: +match[1], longitude: +match[2] };
  return { latitude: 53.037, longitude: 158.655 };
}
const state = {
  ...initialPoint(window.location.hash),
  address: null,
  polygon: null,
  drawing: false,
  draft: [],
  generation: 0,
};
const site = () => ({ latitude: state.latitude, longitude: state.longitude });
const pair = () => [state.latitude, state.longitude];
const relative = (lon, origin = state.longitude) => origin + ((lon - origin + 540) % 360) - 180;
const wrapLon = (lon) => ((((lon + 180) % 360) + 360) % 360) - 180;
const asLatLngs = (points) =>
  points.map(([lon, lat]) => [
    lat,
    relative(lon, state.drawing ? map.getCenter().lng : state.longitude),
  ]);
const map = L.map('map', {
  zoomControl: false,
  preferCanvas: true,
  zoomSnap: 0.25,
  minZoom: 2,
  maxZoom: 19,
  worldCopyJump: true,
}).setView(pair(), 6);
L.control
  .zoom({ position: 'topright', zoomInTitle: 'Приблизить', zoomOutTitle: 'Отдалить' })
  .addTo(map);
scaleBar(map);
map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
map.attributionControl.addAttribution('Natural Earth · PB2002');
map.createPane('base');
map.getPane('base').style.zIndex = 180;
map.createPane('labels');
map.getPane('labels').style.zIndex = 220;
map.getPane('base').style.pointerEvents = 'none';
map.getPane('labels').style.pointerEvents = 'none';
const street = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19,
  attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
});
const layers = {
  bounds: L.layerGroup().addTo(map),
  cities: L.layerGroup().addTo(map),
  motion: L.layerGroup().addTo(map),
  selection: L.layerGroup().addTo(map),
  quakes: L.layerGroup().addTo(map),
  draft: L.layerGroup().addTo(map),
};
const marker = L.marker(pair(), {
  draggable: true,
  title: 'Площадка. Перетащите для перемещения',
  autoPan: true,
  zIndexOffset: 1000,
  icon: L.divIcon({
    className: 'pin',
    html: '<div></div>',
    iconSize: [30, 36],
    iconAnchor: [15, 36],
  }),
}).addTo(map);
let cities = [],
  tileCount = 0;
function citiesOnMap() {
  layers.cities.clearLayers();
  if (streetIsActive()) return;
  cityLabels(map, layers.cities);
}
function cityLabels(target, group) {
  const view = target.getBounds(),
    seen = [];
  for (const [name, , , lat, sourceLon] of cities) {
    const lon = relative(sourceLon, target.getCenter().lng);
    if (!view.contains([lat, lon])) continue;
    const p = target.latLngToContainerPoint([lat, lon]);
    if (p.x > target.getSize().x - 75 || p.y > target.getSize().y - 30) continue;
    if (seen.some((q) => Math.abs(p.x - q.x) < 120 && Math.abs(p.y - q.y) < 28)) continue;
    seen.push(p);
    L.marker([lat, lon], {
      interactive: false,
      keyboard: false,
      pane: 'labels',
      icon: L.divIcon({ className: 'city', html: elem('span', '• ' + name), iconSize: [0, 0] }),
    }).addTo(group);
    if (seen.length >= 25) break;
  }
}
// Один источник состояния слоёв для меню, карты и сброса.
const layerActions = {};
const layerEnabled = (id) => $(id).getAttribute('aria-pressed') === 'true';
function setLayer(id, active) {
  $(id).setAttribute('aria-pressed', String(active));
  layerActions[id]?.();
}
for (const item of $('layerList').querySelectorAll('button')) {
  item.onclick = () => setLayer(item.id, !layerEnabled(item.id));
}
function streetIsActive() {
  return map.hasLayer(street) && tileCount > 0;
}
function setStreets() {
  tileCount = 0;
  if (layerEnabled('streets')) street.addTo(map);
  else street.remove();
  citiesOnMap();
}
street.on('tileload', () => {
  if (!map.hasLayer(street)) return;
  tileCount++;
  layers.cities.clearLayers();
});
street.on('tileerror', () => {
  if (map.hasLayer(street)) {
    setLayer('streets', false);
    warn('hint', 'Улицы недоступны. Используется локальная карта Natural Earth.');
  }
});
layerActions.streets = setStreets;
setStreets();
map.on('moveend', citiesOnMap);
reliefLayer().addTo(map);
const placesReady = request('/web/places.json').then((data) => {
  cities = data;
  citiesOnMap();
  refreshLabels();
});
request('/web/boundaries.geojson').then((data) => {
  for (const f of data.features) {
    const parts =
      f.geometry.type === 'MultiLineString' ? f.geometry.coordinates : [f.geometry.coordinates];
    for (const coords of parts) {
      let prev = coords[0][0];
      const points = coords.map(([lon, lat]) => [lat, (prev = relative(lon, prev))]);
      L.polyline(points, {
        color: '#e65f28',
        weight: 2.6,
        dashArray: '8 5',
        interactive: false,
        opacity: 0.93,
      }).addTo(layers.bounds);
    }
  }
});
function visibility(id, layer) {
  layerActions[id] = () => {
    if (layerEnabled(id)) layer.addTo(map);
    else layer.remove();
  };
}
visibility('showBound', layers.bounds);
visibility('showArrow', layers.motion);
const contourStyle = {
  renderer: L.svg(),
  color: 'var(--outline)',
  weight: 2.5,
  fillColor: 'var(--outline)',
  fillOpacity: 0.11,
  interactive: false,
};
let selection,
  timer,
  calculating = false;
const radiusField = $('radius');
const radiusValid = () => radiusField.validity.valid && radiusField.valueAsNumber >= 1;
// Точка на той же широте, на расстоянии радиуса по сферической модели Leaflet.
const grip = L.marker(pair(), {
  draggable: true,
  keyboard: false,
  zIndexOffset: 950,
  title: 'Потяните за точку, чтобы изменить радиус',
  icon: L.divIcon({ className: 'radius-grip', html: '<span></span>', iconSize: [32, 32] }),
});
function placeGrip() {
  if (state.drawing || state.polygon || !radiusValid() || Math.abs(state.latitude) > 85) {
    grip.remove();
    return;
  }
  const ratio =
    Math.sin((radiusField.valueAsNumber * 500) / L.CRS.Earth.R) /
    Math.cos((state.latitude * Math.PI) / 180);
  if (ratio > 1) {
    grip.remove();
    return;
  }
  grip.setLatLng([state.latitude, state.longitude + (360 * Math.asin(ratio)) / Math.PI]).addTo(map);
}
grip.on('dragstart', () => {
  invalidate();
});
grip.on('drag', () => {
  const km = map.distance(pair(), grip.getLatLng()) / 1000;
  radiusField.value = Math.max(1, Math.min(1000, Math.round(km * 10) / 10));
  selection.setRadius(radiusField.valueAsNumber * 1000);
  warn('hint', 'Радиус района · ' + fmt(radiusField.valueAsNumber) + ' км');
});
grip.on('dragend', () => applyRadius());
function redraw(syncCoordinates = true) {
  layers.selection.clearLayers();
  selection = state.polygon
    ? L.polygon(asLatLngs(state.polygon), contourStyle)
    : L.circle(pair(), { ...contourStyle, radius: (Number($('radius').value) || 1) * 1000 });
  selection.addTo(layers.selection);
  marker.setLatLng(pair());
  placeGrip();
  if (syncCoordinates) {
    $('lat').value = +state.latitude.toFixed(7);
    $('lon').value = +state.longitude.toFixed(7);
  }
  $('location').textContent = state.address || '';
  $('radius').disabled = !!state.polygon || state.drawing;
  $('circle').classList.toggle('picked', !state.drawing && !state.polygon);
  $('circle').setAttribute('aria-pressed', String(!state.drawing && !state.polygon));
  $('draw').setAttribute('aria-pressed', String(!!state.polygon || state.drawing));
  $('draw').classList.toggle('picked', !!state.polygon || state.drawing);
  $('drawtools').hidden = !state.drawing && !state.polygon;
  $('cancelDraw').hidden = $('finish').hidden = $('undo').hidden = !state.drawing;
  $('drawingHelp').hidden = !state.drawing;
  $('redraw').textContent = state.drawing ? 'Заново' : 'Новый контур';
  $('go').disabled = calculating;
  marker.dragging[state.drawing ? 'disable' : 'enable']();
}
function fit() {
  if (Math.abs(state.latitude) > 85) {
    map.setView(pair(), 5);
    return;
  }
  map.fitBounds(selection.getBounds(), { padding: [36, 48], maxZoom: 15, animate: false });
}
$('focus').onclick = fit;
function filters() {
  return {
    ...site(),
    polygon: state.polygon,
    radius_km: state.polygon ? 200 : Number($('radius').value),
    start_year: +fields.start_year.value,
    end_year: +fields.end_year.value,
    min_mw: +fields.min_mw.value,
  };
}
function invalidate() {
  clearZones();
  state.generation++;
  desk?.clear();
  warn('error', '');
}
const previewSections = {
  stats: $('stats').closest('section'),
  plates: $('plates').closest('section'),
};
function previewReady(id, data) {
  previewSections[id].hidden = false;
  desk?.ready(id, data);
}
function refresh(withMotion = true) {
  invalidate();
  clearTimeout(timer);
  layers.quakes.clearLayers();
  previewSections.stats.hidden = true;
  if (withMotion) previewSections.plates.hidden = true;
  desk?.pending(withMotion);
  $('range').textContent = '';
  $('stats').replaceChildren();
  $('annualPreview').replaceChildren();
  $('statnote').textContent = 'Отбор событий…';
  if (withMotion) {
    currentMotion = null;
    layers.motion.clearLayers();
    $('plates').replaceChildren();
    $('tectnote').textContent = 'Получение параметров плит…';
    $('itrfdata').textContent = '';
  }
  const g = state.generation;
  timer = setTimeout(() => {
    if (g === state.generation) {
      updateStats(g);
      if (withMotion || !currentMotion || !previewSections.plates.querySelector('b'))
        updateMotion(g);
    }
  }, 230);
}
function pick(lat, lon, { address = null, zoom = null, keep = false } = {}) {
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) {
    warn('hint', 'Широта должна быть от −90 до 90, долгота от −180 до 180.', true);
    return;
  }
  ticket++;
  if (state.drawing) stopDrawing();

  Object.assign(state, { latitude: lat, longitude: lon, address });
  if (!keep) state.polygon = null;
  $('query').value = address || '';
  $('matches').hidden = true;
  redraw();
  if (zoom !== null) map.setView(pair(), zoom, { animate: false });
  if (!state.polygon && radiusValid() && !map.getBounds().contains(selection.getBounds())) fit();
  warn(
    'hint',
    Math.abs(lat) > 85
      ? 'Проекция карты обрезает полярные области. Расчёт использует введённую широту.'
      : state.polygon
        ? 'Выбран контур. Клик внутри переместит площадку. Клик снаружи начнёт новый контур.'
        : 'Маркер задаёт центр района. Потяните за точку на окружности, чтобы изменить радиус.',
  );
  refresh();
}
function coordinates() {
  return ['lat', 'lon'].map((id) =>
    $(id).value.trim() ? Number($(id).value.replace(',', '.')) : NaN,
  );
}
function manual() {
  const [lat, lon] = coordinates();
  if (state.polygon && Number.isFinite(lat + lon)) moveInside(lat, lon, true);
  else {
    if (!radiusField.reportValidity()) return;
    pick(lat, lon);
    fit();
  }
}
$('locate').onclick = manual;
for (const id of ['lat', 'lon'])
  $(id).onkeydown = (e) => {
    if (e.key === 'Enter') manual();
  };
function applyRadius() {
  if (state.drawing || state.polygon) return;
  if (!radiusValid()) {
    warn('hint', 'Введите радиус от 1 до 1000 км.', true);
    return;
  }
  redraw(false);
  fit();
  refresh(false);
  warn(
    'hint',
    'Радиус района · ' +
      fmt(radiusField.valueAsNumber) +
      ' км. Точку на окружности можно перетаскивать.',
  );
}
radiusField.oninput = () => {
  if (state.polygon || state.drawing) return;
  if (!radiusValid()) {
    grip.remove();
    invalidate();
    warn('hint', 'Введите радиус от 1 до 1000 км.', true);
    return;
  }
  applyRadius();
};
radiusField.onkeydown = (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    applyRadius();
  }
};
let drawingRevision = 0;
function stopDrawing() {
  drawingRevision++;
  state.drawing = false;
  state.draft = [];
  layers.draft.clearLayers();
  map.doubleClickZoom.enable();
}
function draft() {
  drawingRevision++;
  layers.draft.clearLayers();
  const points = asLatLngs(state.draft);
  if (points.length) {
    (points.length > 2 ? L.polygon : L.polyline)(points, {
      ...contourStyle,
      dashArray: '5 4',
      fillOpacity: 0.18,
    }).addTo(layers.draft);
    for (const p of points)
      L.circleMarker(p, {
        radius: 5,
        renderer: contourStyle.renderer,
        weight: 2,
        color: 'var(--outline)',
        fillColor: 'white',
        fillOpacity: 1,
        interactive: false,
      }).addTo(layers.draft);
  }
  warn('error', '');
  $('drawingHelp').textContent =
    points.length < 3
      ? 'Для контура нужно минимум три точки. Сейчас отмечено — ' +
        points.length +
        '. Добавьте точки или нажмите «Отмена».'
      : 'При расчёте контур замкнётся автоматически.';
  $('finish').disabled = points.length < 3;
  $('undo').disabled = !points.length;
  warn(
    'hint',
    'Поставьте на карте от 3 до 100 вершин и нажмите «Готово». Вершин — ' +
      points.length +
      '. Esc — отменить.',
  );
}
function startContour(first = null) {
  if (calculating) invalidate();
  desk?.clear();
  clearZones();
  warn('error', '');
  state.draft = first ? [first] : [];
  state.drawing = true;
  map.doubleClickZoom.disable();
  redraw();
  layers.selection.clearLayers();
  draft();
}
$('draw').onclick = $('redraw').onclick = () => startContour();
$('undo').onclick = () => {
  state.draft.pop();
  draft();
};
function cancelDrawing() {
  stopDrawing();
  redraw();
  warn('error', '');
  warn('hint', 'Рисование отменено. Прежняя область сохранена.');
}
$('cancelDraw').onclick = cancelDrawing;
$('circle').onclick = () => {
  stopDrawing();
  if (!radiusValid()) radiusField.value = 200;
  pick(...pair(), { address: state.address });
  fit();
};
async function finishContour() {
  const revision = drawingRevision;
  const polygon = state.draft.slice();
  try {
    const chosen = await post('region-point', { ...site(), polygon });
    if (!state.drawing || revision !== drawingRevision) return;
    state.polygon = polygon;
    pick(chosen.latitude, chosen.longitude, {
      keep: true,
      address: chosen.moved ? null : state.address,
    });
    if (chosen.moved)
      warn(
        'hint',
        'Площадка перенесена внутрь контура. Нажмите в нужном месте внутри района, чтобы уточнить её.',
      );
    return true;
  } catch (e) {
    if (revision === drawingRevision) {
      warn('hint', e.message, true);
      $('drawingHelp').textContent = e.message;
    }
    return false;
  }
}
$('finish').onclick = finishContour;
async function moveInside(latitude, longitude, pan = false, drawOutside = false) {
  const revision = ++drawingRevision;
  const polygon = state.polygon;
  if (polygon) {
    try {
      const r = await post('region-point', { latitude, longitude, polygon });
      if (revision !== drawingRevision || state.polygon !== polygon) return;
      if (r.moved && drawOutside) return startContour([longitude, latitude]);
      if (r.moved)
        throw Error('Точка за пределами района. Выберите точку внутри или вернитесь к радиусу.');
    } catch (e) {
      if (revision !== drawingRevision) return;
      redraw();
      warn('hint', e.message, true);
      return;
    }
  }
  pick(latitude, longitude, { keep: true, zoom: pan ? map.getZoom() : null });
}
map.on('click', (e) => {
  const { lat, lng } = e.latlng.wrap();
  if (state.drawing) {
    if (state.draft.length < 100) state.draft.push([lng, lat]);
    draft();
  } else moveInside(lat, lng, false, true);
});
marker.on('dragend', () => {
  const { lat, lng } = marker.getLatLng().wrap();
  moveInside(lat, lng);
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !document.querySelector('dialog[open]') && !e.defaultPrevented) {
    if (!$('matches').hidden) e.preventDefault();
    $('matches').hidden = true;
    if (state.drawing) {
      cancelDrawing();
      e.preventDefault();
    }
  }
});
document.addEventListener('click', (e) => {
  if (!e.target.closest('.locator')) $('matches').hidden = true;
});
let ticket = 0;
$('query').oninput = () => {
  ticket++;
  $('matches').hidden = true;
};
$('searchform').onsubmit = async (ev) => {
  ev.preventDefault();
  const q = $('query').value.trim(),
    id = ++ticket;
  const coords = q.match(/^([+-]?\d+(?:\.\d+)?)\s*[,;\s]\s*([+-]?\d+(?:\.\d+)?)$/);
  if (coords) {
    pick(+coords[1], +coords[2], { zoom: 9 });
    return;
  }
  if (/^[0-9+.,;°\s-]+$/.test(q)) {
    warn('hint', 'Введите широту и долготу через пробел, например 53.037 158.655.', true);
    return;
  }
  const results = $('matches');
  results.hidden = false;
  results.textContent = 'Поиск через Photon…';
  let items = [],
    source;
  const japan = ['япония', 'japan', '日本'].includes(q.toLowerCase());
  if (japan) {
    await placesReady;
    items = cities
      .filter((c) => c[2] === 'Japan')
      .slice(0, 6)
      .map((c) => ({ label: c[0] + ', Япония', latitude: c[3], longitude: c[4], kind: 'city' }));
    source = 'Япония · выберите город и уточните участок на карте';
  } else
    try {
      const data = await post('geocode', { query: q });
      items = data.items;
      source = data.source + (data.status === 'stale' ? ' · сохранённый ответ' : '');
    } catch (e) {
      source = e.message;
    }
  if (id !== ticket) return;
  if (!items.length && q.length >= 3) {
    const needle = q.toLowerCase();
    items = cities
      .filter((c) => c.slice(0, 2).some((n) => n && n.toLowerCase().includes(needle)))
      .slice(0, 5)
      .map((c) => ({
        label: c[0] + ', ' + (c[2] === 'Japan' ? 'Япония' : c[2]),
        latitude: c[3],
        longitude: c[4],
        kind: 'city',
      }));
    if (items.length) source = 'Локальный справочник городов · Natural Earth';
  }
  results.replaceChildren(
    elem('small', items.length ? source : source + ' · Адрес не найден. Уточните город и улицу.'),
  );
  for (const item of items) {
    const btn = elem('button', item.label);
    btn.type = 'button';
    btn.onclick = () =>
      pick(item.latitude, item.longitude, {
        address: item.label,
        zoom: item.house_number ? 17 : item.kind === 'street' ? 15 : 11,
      });
    results.append(btn);
  }
};
function arrow(vector, primary = false) {
  const angle = vector.azimuth_deg;
  if (angle == null) return;
  const color = primary ? 'var(--local-vector)' : 'var(--vector)',
    len = primary ? 41 : Math.min(38, 16 + vector.speed_mm_year * 0.25);
  const icon = L.divIcon({
    className: 'vect',
    iconSize: [48, 48],
    iconAnchor: [24, 24],
    html:
      '<svg width="48" height="48" viewBox="0 0 48 48"><g transform="rotate(' +
      angle +
      ' 24 24)"><path d="M24 24v-' +
      len +
      'm-5 7 5-7 5 7" fill="none" stroke="' +
      color +
      '" stroke-width="' +
      (primary ? 3.8 : 2.6) +
      '" stroke-linecap="round" stroke-linejoin="round"/></g></svg>',
  });
  L.marker([vector.latitude, relative(vector.longitude)], {
    icon,
    interactive: false,
    keyboard: false,
    opacity: primary ? 1 : 0.87,
  }).addTo(layers.motion);
}
let currentMotion;
function drawArrows() {
  layers.motion.clearLayers();
  if (!currentMotion) return;
  const used = [map.latLngToContainerPoint(pair())];
  if (!currentMotion.itrf && currentMotion.gsrm && map.getZoom() > 8) {
    arrow({ ...currentMotion.gsrm, ...site() });
  }
  for (const v of currentMotion.vectors) {
    const pos = map.latLngToContainerPoint([v.latitude, relative(v.longitude)]);
    if (used.some((p) => p.distanceTo(pos) < 63)) continue;
    used.push(pos);
    arrow(v);
  }
  if (currentMotion.itrf) arrow({ ...currentMotion.itrf, ...site() }, true);
}
map.on('zoomend', drawArrows);
async function updateMotion(g) {
  try {
    const data = await post('tectonics', { ...site(), rings: 5, include_itrf: false });
    if (state.generation !== g) return;
    currentMotion = data;
    drawArrows();
    const b = data.boundary,
      v = data.gsrm;
    const plate = data.plates.map((p) => p.name).join(' / ') || 'Не определена';
    cards('plates', [
      ['Плита под участком', plate, 'по карте PB2002'],
      ['До границы плит', fmt(b.distance_km, 1) + ' км', b.pair + ' · ' + b.label],
      ['Скорость движения', fmt(b.relative_mm_year) + ' мм/год', 'плит относительно друг друга'],
    ]);
    $('tectnote').textContent = v
      ? 'Стрелки показывают направление движения по данным GSRM. Скорость в ячейке участка — ' +
        fmt(v.speed_mm_year) +
        ' мм/год, азимут ' +
        fmt(v.azimuth_deg) +
        '° от севера.'
      : 'В ячейке нет данных GSRM.';
    previewReady('plates', data);
    if (!$('itrf').checked) {
      $('itrfdata').textContent = '';
      return;
    }
    warn('itrfdata', 'Запрос в EarthScope…');
    const ext = await post('tectonics', { ...site(), rings: 0, include_itrf: true });
    if (g !== state.generation || !$('itrf').checked) return;
    currentMotion.itrf = ext.itrf;
    drawArrows();
    const m = ext.itrf;
    warn(
      'itrfdata',
      m
        ? 'ITRF2020 · ' +
            m.reference +
            ' · ' +
            fmt(m.speed_mm_year) +
            ' мм/год · азимут ' +
            fmt(m.azimuth_deg) +
            '°. Фиолетовая стрелка показывает расчётное движение точки. Разбиение на плиты отличается от PB2002.' +
            (ext.itrf_status === 'stale'
              ? ' Сохранённый ответ от ' + m.retrieved.slice(0, 10) + '.'
              : '')
        : 'Нет данных EarthScope. Сохранены локальные слои PB2002 и GSRM.',
      !m,
    );
  } catch (e) {
    if (g === state.generation) {
      warn('tectnote', 'Данные о плитах недоступны. ' + e.message, true);
      previewReady('plates');
    }
  }
}
$('itrf').onchange = () => updateMotion(state.generation);
async function updateStats(g) {
  const body = filters();
  let loaded = false;
  try {
    if (!body.polygon && !radiusValid()) throw Error('Введите радиус от 1 до 1000 км.');
    const d = await post('analytics', body);
    if (g !== state.generation) return;
    const s = d.stats;
    $('range').textContent =
      (body.polygon ? 'Выделенный контур' : 'Радиус ' + fmt(body.radius_km, 1) + ' км') +
      ' · ' +
      body.start_year +
      '–' +
      body.end_year +
      ' · Mw ≥ ' +
      fmt(body.min_mw);
    cards('stats', [
      ['Всего событий', fmt(s.count), 'магнитуда от ' + fmt(body.min_mw)],
      ['Наибольшая', fmt(s.maximum), 'магнитуда Mw'],
      ['Магнитуда от 6', fmt(s.m6_count), 'из общего числа'],
    ]);
    previewReady('stats', d);
    loaded = true;
    warn(
      'statnote',
      s.count
        ? s.unknown_mw
          ? 'Записей без магнитуды Mw — ' + s.unknown_mw + '.'
          : ''
        : 'В выбранном районе за этот период событий с заданной магнитудой нет.',
    );
    if (!layerEnabled('showQuakes') || !s.count) return;
    const points = await post('epicenters?limit=2000', body);
    if (g !== state.generation || !layerEnabled('showQuakes')) return;
    layers.quakes.clearLayers();
    for (const f of points.features) {
      const [lon, lat] = f.geometry.coordinates,
        p = f.properties;
      L.circleMarker([lat, relative(lon)], {
        interactive: false,
        radius: Math.min(9, Math.max(2, p.magnitude - 3)),
        weight: 0.7,
        color: '#fff',
        fillColor: p.magnitude >= 6 ? '#af341d' : '#dc8b24',
        fillOpacity: 0.78,
      }).addTo(layers.quakes);
    }
    $('statnote').textContent +=
      ' На карте ' + points.features.length + ' из ' + points.total + ' событий.';
  } catch (e) {
    if (g === state.generation) {
      if (loaded)
        return warn('statnote', 'Не удалось показать эпицентры на карте. ' + e.message, true);
      warn('statnote', 'Не удалось получить события. ' + e.message, true);
      previewReady('stats');
    }
  }
}
layerActions.showQuakes = () => {
  layers.quakes.clearLayers();
  updateStats(state.generation);
};
function markProjectChanged() {
  if (calculating) return refresh(false);
  desk?.clear();
  clearZones();
}
for (const id of ['lat', 'lon', 'query']) $(id).addEventListener('input', markProjectChanged);
project.oninput = (e) => {
  if (['start_year', 'end_year', 'min_mw'].includes(e.target.name)) refresh(false);
  else markProjectChanged();
};
// Карта сохранённого расчёта не зависит от навигации по текущему каталогу.
const probabilityLabel = (p) =>
  p == null ? 'Нет оценки' : (p > 0 && p < 0.0001 ? '< 0,01' : fmt(p * 100, 2)) + ' %';
function renderResult(d) {
  if ($('expand').getAttribute('aria-pressed') === 'true') $('expand').click();
  const p = d.project,
    v = d.forecast?.values;
  $('place').textContent = p.name + ' · ' + p.year;
  $('report').href = d.report_url;
  $('report').download = 'GeoSystem_' + d.id.slice(0, 12) + '.pdf';
  if (!d.decision.verdict && !v)
    d = { ...d, limitation: 'Для уточнения годовой оценки повторите расчёт.' };
  renderAdvice(d.decision);
  portfolio.result(d);
  const location = p.address || fmt(p.latitude, 5) + '°, ' + fmt(p.longitude, 5) + '°';
  const area = p.polygon ? 'Выделенный контур' : 'Радиус ' + fmt(p.radius_km) + ' км';
  $('note').textContent = [
    location,
    area,
    fields.building_type.selectedOptions[0].textContent,
  ].join(' · ');
  if (!d.decision.advice?.site) {
    $('note').textContent +=
      ' · ' +
      fmt(d.stats.count) +
      ' событий за ' +
      p.start_year +
      '–' +
      p.end_year +
      ' гг. ' +
      (d.limitation ||
        (v
          ? 'Вероятность землетрясения магнитудой от 6 в ячейке участка за год — ' +
            probabilityLabel(v.p_m6) +
            '.'
          : ''));
  }
  renderDashboards(d);
  renderGround(d.soil);
  desk.result(d);
  renderHazard(d);
}
project.onsubmit = async (ev) => {
  ev.preventDefault();
  if (calculating) return;
  if (state.drawing) {
    if (state.draft.length < 3) {
      warn('error', 'Контур не закончен. Добавьте точки или вернитесь к радиусу.', true);
      $('drawtools').scrollIntoView({ block: 'center' });
      $('cancelDraw').focus({ preventScroll: true });
      return;
    }
    if (!(await finishContour()) || calculating) return;
  }
  if (!$('radius').reportValidity() || (!$('radius').disabled && !+$('radius').value))
    return warn('error', 'Задайте радиус от 1 до 1000 км.', true);
  if ($('query').value.trim() && $('query').value.trim() !== state.address)
    return warn('error', 'Выберите найденный адрес или очистите строку поиска.', true);
  const [lat, lon] = coordinates();
  if (!Number.isFinite(lat + lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180)
    return warn('error', 'Укажите широту от −90 до 90 и долготу от −180 до 180.', true);
  if (Math.abs(lat - state.latitude) > 1e-7 || Math.abs(lon - state.longitude) > 1e-7) {
    if (state.polygon)
      return warn('error', 'Подтвердите точку внутри контура кнопкой «Перейти».', true);
    pick(lat, lon);
    fit();
  }
  const compare = ev.submitter === $('saveForCompare');
  if (compare && !portfolio.checkPoint()) return;
  const g = state.generation;
  const data = {
    ...Object.fromEntries(new FormData(project)),
    ...filters(),
    year: +fields.year.value,
    include_itrf: $('itrf').checked,
    include_soil: $('soilOnline').checked,
    address: state.address,
  };
  calculating = true;
  if (compare) portfolio.saving(true);
  $('go').setAttribute('aria-busy', 'true');
  $('go').disabled = true;
  warn(
    'error',
    data.include_soil ? 'Получаем данные о грунтах и рассчитываем оценку…' : 'Выполняется расчёт…',
  );
  try {
    const result = await post('assessments', data);
    warn('error', '');
    if (compare && g === state.generation) portfolio.add(result, true);
    else if (g === state.generation) renderResult(result);
    else warn('error', 'Параметры изменились. Предыдущий расчёт сохранён в истории.');
  } catch (e) {
    if (compare) $('trayStatus').textContent = e.message;
    warn('error', e.message, true);
  } finally {
    calculating = false;
    if (compare) portfolio.saving(false);
    $('go').removeAttribute('aria-busy');
    $('go').disabled = false;
  }
};
$('recent').onclick = async () => {
  $('historyInfo').textContent = '';
  $('history').showModal();
  const list = $('records');
  list.textContent = 'Загрузка…';
  try {
    const records = await request('/v1/assessments');
    list.textContent = records.length ? '' : 'Оценок пока нет.';
    for (const item of records) {
      const b = elem('button', item.name);
      b.append(elem('small', new Date(item.created).toLocaleString('ru-RU')));
      if (item.recommendation) b.append(elem('small', item.recommendation));
      b.onclick = async () => {
        try {
          const d = await request('/v1/assessments/' + item.id),
            p = d.project;
          $('history').close();
          if (calculating) invalidate();
          desk.edit();
          stopDrawing();
          project.reset();
          for (const [k, v] of Object.entries(p))
            if (fields.namedItem(k)) fields.namedItem(k).value = v;
          $('radius').value = p.radius_km;
          state.polygon = p.polygon || null;
          $('itrf').checked = false;
          pick(p.latitude, p.longitude, { address: p.address || null, keep: true });
          $('soilOnline').checked = false;
          fit();
          renderResult(d);
          $('note').textContent += ' · Из истории';
        } catch (e) {
          list.textContent = e.message;
        }
      };
      portfolio.historyRow(list, b, item);
    }
  } catch (e) {
    list.textContent = e.message;
  }
};
document
  .querySelectorAll('.close')
  .forEach((button) => (button.onclick = () => button.closest('dialog').close()));
async function health() {
  try {
    const d = await request('/health/ready');
    $('health').textContent = 'Прогноз доступен';
    $('health').className = 'ok';
    $('collector').textContent =
      'Сборщик подключён · ревизия USGS ' +
      d.catalog_revision +
      ' · ' +
      (d.collector.sync_minutes
        ? 'обновление каждые ' + d.collector.sync_minutes + ' мин.'
        : 'автообновление отключено.');
  } catch (e) {
    $('health').textContent = 'Проверить сервисы';
    $('health').className = '';
    $('collector').textContent = e.message;
  }
}
$('sources').onclick = () => {
  $('data').showModal();
  health();
};
async function update(url, body) {
  warn('io', 'Загрузка…');
  try {
    const d = await post(url, body, true);
    warn('io', 'Получено ' + (d.received ?? 0) + ', изменений ' + d.changed);
    health();
    refresh(false);
  } catch (e) {
    warn('io', e.message, true);
  }
}
for (const btn of document.querySelectorAll('[data-src]'))
  btn.onclick = () => update('events/sync', { source: btn.dataset.src });
$('upload').onclick = () => {
  const file = $('file').files[0];
  if (!file) return warn('io', 'Выберите файл');
  const form = new FormData();
  form.append('file', file);
  update('events/upload', form);
};
$('reset').onclick = () => {
  desk.edit();
  project.reset();
  $('radius').value = 200;
  $('itrf').checked = false;
  $('showQuakes').setAttribute('aria-pressed', 'false');
  setLayer('showZones', false);
  for (const id of ['showArrow', 'showBound']) {
    setLayer(id, true);
  }
  pick(53.037, 158.655);
  fit();
};
$('home').onclick = () => desk.edit();
$('radius').required = true;
