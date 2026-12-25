'use strict';
function renderGround(info) {
  $('soilDash').hidden = !info;
  if (!info) return;
  const u = info.usgs,
    s = info.isric,
    grid = u.data,
    soil = s.data;
  $('soilLocation').textContent = fmt(info.latitude, 5) + '°, ' + fmt(info.longitude, 5) + '°';
  $('soilValue').textContent = info.vs30 == null ? 'Нет данных' : fmt(info.vs30) + ' м/с';
  $('soilBasis').textContent = info.basis_label;
  $('soilReport').textContent = info.survey_ref ? 'Документ · ' + info.survey_ref : '';
  $('soilNode').textContent = grid
    ? 'Сетка USGS · ' +
      fmt(grid.vs30) +
      ' м/с. Расстояние до узла — ' +
      fmt(grid.offset_km) +
      ' км.'
    : 'Нет подходящего узла USGS.';
  $('soilWarning').textContent = info.warning;
  $('usgsTrace').textContent =
    'USGS ShakeMap · ' +
    u.label +
    (grid
      ? ' · ' + grid.event_id + ' · v' + grid.version + ' · ' + grid.processed.slice(0, 10)
      : '');
  $('isricTrace').textContent =
    'ISRIC · ' +
    s.label +
    (soil ? ' · ' + soil.product + ' · ' + soil.retrieved.slice(0, 10) + ' · CC BY 4.0' : '');
  if (!info.usgs.data || !soil) {
    if ([u.status, s.status].includes('outside'))
      $('soilWarning').textContent +=
        ' Для поиска за пределами локальных слоёв включите запрос грунтов и повторите расчёт.';
  }
  $('matrixGroup').hidden = !grid;
  $('matrix').replaceChildren();
  $('soilLegend').replaceChildren();
  if (grid) {
    const labels = ['< 180', '180 – < 360', '≥ 360', 'Нет оценки'];
    const colors = ['#be4c36', '#f0ac43', '#338980', '#d1dce3'];
    labels.forEach((value, i) => {
      const item = elem('span', value),
        dot = elem('i', '');
      dot.style.backgroundColor = colors[i];
      item.prepend(dot);
      $('soilLegend').append(item);
    });
    grid.window.forEach((line, i) =>
      line.forEach((v, j) => {
        const cell = elem('span', '');
        cell.style.backgroundColor = colors[v == null ? 3 : v < 180 ? 0 : v < 360 ? 1 : 2];
        if (i === 5 && j === 5) cell.className = 'node';
        cell.title = v == null ? 'Нет оценки' : fmt(v) + ' м/с';
        $('matrix').append(cell);
      }),
    );
    $('nodeLabel').textContent =
      'Север ↑ · шаг ' + fmt(grid.dx_km) + ' × ' + fmt(grid.dy_km) + ' км. Центр — узел USGS.';
  }
  const profile = $('textureProfile');
  profile.replaceChildren();
  if (!soil) {
    profile.append(
      elem(
        'p',
        'Профиль для этой точки отсутствует. Пропуски не заменяются данными соседней территории.',
      ),
    );
    return;
  }
  if (soil.scope === 'regional') {
    const hint = elem(
      'p',
      'Состав почвы в окрестностях · сетка 10 км. До центра ячейки ' +
        fmt(soil.offset_km) +
        ' км. Для участка нет полного состава. Эти доли не участвуют в выборе рекомендаций.',
    );
    hint.className = 'regional-note';
    profile.append(hint);
  }
  const table = elem('table', ''),
    head = table.createTHead().insertRow();
  for (const [text, cls] of [
    ['Слой, см', ''],
    ['Песок, %', 'sand'],
    ['Пыль, %', 'silt'],
    ['Глина, %', 'clay'],
    ['Плотность, г/см³', ''],
  ]) {
    const th = elem('th', text);
    th.className = cls;
    th.scope = 'col';
    head.append(th);
  }
  const body = table.createTBody();
  for (const r of soil.profile) {
    const row = body.insertRow();
    row.insertCell().textContent = r.depth_cm.replace('-', '–');
    for (const key of ['sand', 'silt', 'clay', 'bdod']) row.insertCell().textContent = fmt(r[key]);
    const line = body.insertRow().insertCell();
    line.colSpan = 5;
    const strip = elem('div', '');
    strip.className = 'soilStrip';
    if (r.sand != null)
      for (const k of ['sand', 'silt', 'clay']) {
        const part = elem('i', '');
        part.style.width = r[k] + '%';
        part.className = k;
        strip.append(part);
      }
    line.append(strip);
  }
  profile.append(
    table,
    elem(
      'p',
      'Последний столбец — плотность сухого мелкозёма. Прочерк означает отсутствие данных.',
    ),
  );
}
