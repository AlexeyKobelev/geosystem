'use strict';
// Порядок задаётся составом данных. Открытие раздела меняет только
// выделение и содержимое рабочей области, все кнопки остаются на месте.
desk = (() => {
  const main = document.querySelector('main'),
    stage = $('stage'),
    tiles = $('tiles'),
    previews = document.querySelector('.observations'),
    context = document.querySelector('.context');
  const chartNames = {
    annual: 'Землетрясения по годам',
    magnitude: 'Распределение магнитуд',
    depth: 'Глубина очагов',
  };
  const titles = {
    ...chartNames,
    editor: 'Оценка площадки',
    movement: 'Движение плит',
    hazard: 'Карта сейсмической опасности',
    overview: 'Заключение по площадке',
    designBrief: 'Что предусмотреть в проекте',
    impactDash: 'Сотрясения на площадке',
    historyDash: 'История землетрясений',
    forecastDash: 'Прогноз землетрясений',
    soilDash: 'Грунтовые условия',
    plateDash: 'Движение плит',
  };
  const outlines = {
    annual: 'M4 20V12M10 20V5M16 20V9M22 20V2',
    magnitude: 'M2 12h5l3-9 4 18 3-9h5',
    depth: 'm3 6 9-4 9 4-9 4zM3 11l9 4 9-4M3 16l9 4 9-4',
    movement: 'M4 5h14m-4-4 4 4-4 4M20 17H6m4-4-4 4 4 4',
    editor: 'M9 4 3 6v15l6-2 6 2 6-2V4l-6 2-6-2Zm0 0v15m6 2V6',
    hazard: 'M19 10c0 5-7 12-7 12S5 15 5 10a7 7 0 1 1 14 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
    overview: 'm12 2 8 3v6q0 7-8 11-8-4-8-11V5zM8 11l3 3 5-5',
    designBrief: 'M8 5H5v16h14V5h-3M9 3h6v4H9zM9 12h6m-6 4h4',
    forecastDash: 'M3 18 10 11l4 4 7-10m-7 0h7v7',
    soilDash: 'M3 5h18M3 10q5-2 9 0t9 0M3 15q5-2 9 0t9 0M3 20h18',
  };
  const accent = {
    annual: 'blue',
    magnitude: 'purple',
    depth: 'teal',
    movement: 'amber',
    overview: 'amber',
    impactDash: 'purple',
    forecastDash: 'teal',
    soilDash: 'earth',
    plateDash: 'amber',
  };
  const alias = { impactDash: 'magnitude', historyDash: 'annual', plateDash: 'movement' };
  const outcomeText = {
    candidate: ['К изысканиям', 'Площадка в отборе'],
    conditional: ['Условно', 'Нужны уточнения'],
    seismic: ['Условно', 'Сейсмичность'],
    complex: ['Сложные', 'Грунт и сейсмика'],
    geotechnical: ['Ограничения', 'По грунтам'],
    insufficient: ['Мало данных', 'Уточнить условия'],
  };
  let current = 'editor',
    saved = null,
    live = {},
    defaultPanel = 'editor';
  const panelFor = (key) => (key in chartNames ? 'areaStats' : key);
  const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const titleOf = (key) => titles[key] || 'Площадка';
  function icon(key) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    path.setAttribute('d', outlines[alias[key] || key]);
    svg.append(path);
    return svg;
  }
  function metrics(key) {
    const p = saved?.project || filters(),
      stats = saved?.stats || live.stats?.stats;
    const series = (name) => (saved || live.stats)?.charts?.[name]?.data?.[0];
    const years = p.start_year + '–' + p.end_year;
    const v = saved?.forecast?.values;
    switch (key) {
      case 'annual':
      case 'historyDash':
        return stats
          ? ['Землетрясения', fmt(stats.count), years + ' · Mw≥' + fmt(p.min_mw), series('annual')]
          : ['Землетрясения', 'Нет данных', 'Проверить источник'];
      case 'magnitude':
        return [
          'Макс. магнитуда',
          fmt(stats.maximum) + ' Mw',
          'Mw ≥ 6 · ' + fmt(stats.m6_count),
          series(key),
        ];
      case 'depth':
        return ['Средняя глубина', fmt(stats.mean_depth, 1) + ' км', 'Глубина очагов', series(key)];
      case 'plateDash':
      case 'movement': {
        const t = key === 'movement' ? live.plates : saved.tectonics,
          b = t?.boundary;
        return b
          ? [
              'Движение плит',
              fmt(b.relative_mm_year, 1) + ' мм/год',
              fmt(b.distance_km, 1) + ' км до границы',
            ]
          : ['Движение плит', 'Нет данных', 'Проверить источник'];
      }
      case 'editor':
        return [
          'Параметры',
          p.polygon ? 'Контур' : fmt(p.radius_km, 1) + ' км',
          p.polygon ? 'Границы' : 'Радиус',
        ];
      case 'hazard':
        return ['Карта опасности', probabilityLabel(v?.p_m6), 'Mw ≥ 6 · ' + p.year];
      case 'overview': {
        const a = saved.decision.advice;
        const summary = a?.restriction
          ? [a.restriction.code === 'stop' ? 'Запрет' : 'Ограничения', 'По проекту']
          : outcomeText[a?.site?.code] || ['Архив', 'См. PDF'];
        return ['Заключение', ...summary];
      }
      case 'designBrief': {
        const n = saved.decision.advice.design.length;
        return ['Рекомендации', String(n), n === 1 ? 'Раздел проекта' : 'Разделы проекта'];
      }
      case 'forecastDash':
        return ['Прогноз', probabilityLabel(v.p_m6), 'Mw ≥ 6 · ' + p.year, series('probability')];
      case 'impactDash':
        return [
          'Сотрясения',
          saved.impact.peaks ? fmt(saved.impact.peaks.pga, 4) + ' g' : 'Нет оценки',
          saved.impact.peaks ? 'Пиковое PGA' : 'Что уточнить',
        ];
      case 'soilDash':
        return [
          'Грунты',
          saved.soil.vs30 != null ? fmt(saved.soil.vs30, 1) + ' м/с' : 'Нет Vs30',
          saved.soil.vs30 != null ? 'Скорость Vs30' : 'Условия участка',
        ];
    }
  }

  // Миниатюра по координатам текущего выбора. Рельеф берём только с локальных
  // тайлов. Для карты опасности используем сохранённое изображение расчёта.
  function thumbnail(key) {
    const thumb = elem('span', '');
    thumb.className = 'map-thumb';
    thumb.setAttribute('aria-hidden', 'true');
    if (key === 'hazard') {
      const preview = elem('img', '');
      preview.src = saved.hazard_map.image_url;
      preview.alt = '';
      thumb.append(preview);
    } else {
      const scale = 5,
        origin = map.project(pair(), scale);
      for (const x of new Set([
        Math.floor((origin.x - 72) / 256),
        Math.floor((origin.x + 72) / 256),
      ])) {
        for (const y of new Set([
          Math.floor((origin.y - 50) / 256),
          Math.floor((origin.y + 50) / 256),
        ])) {
          if (y < 0 || y >= 32) continue;
          const part = elem('img', '');
          part.alt = '';
          part.src = '/v1/relief/5/' + ((x + 32) % 32) + '/' + y + '.jpg';
          part.style.left = (x * 256 - origin.x + 72) / 2 + 'px';
          part.style.top = (y * 256 - origin.y + 50) / 2 + 'px';
          thumb.append(part);
        }
      }
    }
    return thumb;
  }
  function makeTile(key) {
    const [label, value, detail, series] = metrics(key);
    const button = elem('button', '');
    button.type = 'button';
    button.className = 'tile';
    button.dataset.section = key;
    button.dataset.tone = accent[key] || 'blue';
    button.setAttribute('aria-controls', panelFor(key));
    button.setAttribute('aria-label', label + ' · ' + value + ' · ' + detail);
    button.title =
      key === 'overview'
        ? saved.decision.advice?.restriction?.title || saved.decision.advice?.site?.title || label
        : titleOf(key);
    const header = elem('span', '');
    header.className = 'tile-label';
    header.append(icon(key), elem('span', label));
    const body = elem('div', '');
    body.className = 'tile-main';
    body.append(elem('b', value));
    if (series?.y?.some((n) => n > 0)) {
      const bars = elem('span', '');
      bars.className = 'spark';
      bars.setAttribute('aria-hidden', 'true');
      if (series.y.length > 12) bars.style.gap = series.y.length > 24 ? '0' : '1px';
      const max = Math.max(...series.y);
      for (const [i, num] of series.y.entries()) {
        const bar = elem('i', '');
        bar.style.height = (100 * num) / max + '%';
        if (String(series.x[i]).endsWith('*')) bar.className = 'partial';
        bars.append(bar);
      }
      body.append(bars);
    }
    button.append(header, body, elem('small', detail));
    if (key === 'editor' || key === 'hazard') {
      button.classList.add('map-tile');
      button.append(thumbnail(key));
    }
    button.onclick = () => open(key, true);
    return button;
  }
  function scrollButtons() {
    const overflow = tiles.scrollWidth > tiles.clientWidth + 1;
    const active = tiles.children.length > 0;
    const prev = $('prevTiles'),
      next = $('nextTiles');
    // Сравниваем с полной шириной, чтобы кнопки сами не создавали переполнение.
    const extra = prev.hidden ? 0 : 2 * (prev.offsetWidth + 6);
    prev.hidden = next.hidden =
      !active || !overflow || tiles.scrollWidth <= tiles.clientWidth + extra + 1;
    prev.disabled = tiles.scrollLeft < 2;
    next.disabled = tiles.scrollLeft + tiles.clientWidth >= tiles.scrollWidth - 2;
  }
  const scrollBy = (dir) =>
    tiles.scrollBy({
      left: dir * tiles.clientWidth * 0.85,
      behavior: reduced() ? 'instant' : 'smooth',
    });
  $('prevTiles').onclick = () => scrollBy(-1);
  $('nextTiles').onclick = () => scrollBy(1);
  new ResizeObserver(markCurrent).observe(tiles);
  tiles.addEventListener('scroll', scrollButtons, { passive: true });
  tiles.addEventListener(
    'wheel',
    (e) => {
      if (
        e.ctrlKey ||
        e.shiftKey ||
        Math.abs(e.deltaX) >= Math.abs(e.deltaY) ||
        tiles.scrollWidth <= tiles.clientWidth
      )
        return;
      tiles.scrollLeft += e.deltaY;
      e.preventDefault();
    },
    { passive: false },
  );
  function tileOrder() {
    if (!saved) {
      return [
        'editor',
        'stats' in live && 'annual',
        live.stats?.stats.maximum != null && 'magnitude',
        live.stats?.stats.mean_depth != null && 'depth',
        'plates' in live && 'movement',
      ].filter(Boolean);
    }
    const a = saved.decision.advice;
    return [
      'editor',
      saved.hazard_map && 'hazard',
      'overview',
      a?.site && a.design?.length && 'designBrief',
      'historyDash',
      saved.forecast?.values && 'forecastDash',
      saved.impact && 'impactDash',
      saved.soil && 'soilDash',
      saved.tectonics?.boundary && 'plateDash',
    ].filter(Boolean);
  }
  function markCurrent() {
    for (const tile of tiles.children) {
      if (tile.dataset.section === current) tile.setAttribute('aria-current', 'page');
      else tile.removeAttribute('aria-current');
    }
    // Не сдвигаем видимые плитки. При возврате по Esc или через шапку
    // показываем активную кнопку, даже если она вышла за край узкой ленты.
    const active = tiles.querySelector('[aria-current]');
    if (active && tiles.scrollWidth > tiles.clientWidth) {
      const strip = tiles.getBoundingClientRect();
      const bounds = active.getBoundingClientRect();
      if (bounds.left < strip.left) tiles.scrollLeft += bounds.left - strip.left;
      else if (bounds.right > strip.right) tiles.scrollLeft += bounds.right - strip.right;
    }
    scrollButtons();
  }
  function paint(replace = false, update = []) {
    const slots = tileOrder();
    if (!slots.includes(current)) {
      current = defaultPanel;
      show();
    }
    const restore = tiles.scrollLeft;
    const old = new Map([...tiles.children].map((node) => [node.dataset.section, node]));
    for (const [i, key] of slots.entries()) {
      const node = (!replace && !update.includes(key) && old.get(key)) || makeTile(key);
      if (old.has(key) && update.includes(key)) node.style.animation = 'none';
      if (tiles.children[i] !== node) tiles.insertBefore(node, tiles.children[i] || null);
      if (!old.has(key) || replace)
        node.style.setProperty('--delay', (replace ? i * 35 : 0) + 'ms');
    }
    while (tiles.children.length > slots.length) tiles.lastChild.remove();
    tiles.scrollLeft = replace ? 0 : restore;
    tiles.dataset.count = slots.length;
    $('previewStatus').hidden = slots.length > 1;
    markCurrent();
  }
  function show(focus = false) {
    const editing = current === 'editor',
      preview = current in chartNames || current === 'movement';
    main.dataset.view = current;
    main.classList.toggle('has-result', !!saved);
    $('editor').hidden = !editing;
    previews.hidden = !preview;
    $('out').hidden = editing || preview;
    for (const panel of [...$('out').children, ...previews.children])
      panel.classList.toggle('is-open', panel.id === panelFor(current));
    $('screenTitle').textContent = titleOf(current);
    context.hidden = !saved || editing;
    $('report').hidden = !saved;
    $('editProject').hidden = editing || !saved;
    $('addSaved').hidden = !saved?.impact || editing;
    $('reset').hidden = $('toggleCompare').hidden = !editing;
    $('back').hidden = current === defaultPanel;
    const label =
      defaultPanel === 'editor'
        ? 'К карте выбора'
        : defaultPanel === 'hazard'
          ? 'К карте опасности'
          : 'К заключению';
    $('back').title = label + ' (Esc)';
    $('back').setAttribute('aria-label', label);
    if (current in chartNames) {
      const series = live.stats?.charts?.[current]?.data?.[0];
      $('liveHeading').textContent = live.stats?.charts?.[current]?.layout?.title?.text || '';
      renderBars($('annualPreview'), series, current);
    }
    stage.scrollTop = 0;
    if (editing) {
      map.invalidateSize({ animate: false });
    } else if (current === 'hazard') showHazardMap();
    if (focus) {
      $('screenTitle').focus({ preventScroll: true });
      if (!reduced())
        $(panelFor(current)).animate(
          [
            { opacity: 0.55, transform: 'translateY(7px)' },
            { opacity: 1, transform: 'translateY(0)' },
          ],
          { duration: 210, easing: 'ease-out' },
        );
    }
  }
  function open(key, focus = false) {
    if (key === current || !tileOrder().includes(key)) return;
    current = key;
    show(focus);
    markCurrent();
  }
  function edit() {
    open('editor');
  }
  function clear() {
    if (!saved) return;
    saved = null;
    defaultPanel = current = 'editor';
    show();
    paint(true);
  }
  function pending(motion) {
    delete live.stats;
    if (motion) delete live.plates;
    // Радиус, контур и координаты могли измениться.
    paint(false, ['editor']);
  }
  function ready(id, data) {
    live[id] = data || null;
    if (id === 'plates') drawVector($('localVector'), data?.gsrm);
    if (!saved) paint(false, id === 'plates' ? ['movement'] : Object.keys(chartNames));
  }
  function result(d) {
    saved = d;
    defaultPanel = current = d.hazard_map ? 'hazard' : 'overview';
    $('toDesign').hidden = !tileOrder().includes('designBrief');
    if (d.tectonics?.boundary) renderSavedMotion(d.tectonics);
    show(true);
    paint(true);
    $('deskMessage').textContent = d.hazard_map
      ? 'Готово. Открыта карта опасности.'
      : 'Готово. Карта опасности недоступна, открыто заключение.';
  }
  function drawVector(target, vector) {
    target.replaceChildren();
    if (!vector || !Number.isFinite(vector.azimuth_deg)) return;
    const ring = elem('div', ''),
      direction = elem('span', ''),
      summary = elem('div', '');
    target.className = 'direction-plot';
    ring.className = 'compass';
    ring.setAttribute('aria-hidden', 'true');
    for (const point of ['С', 'В', 'Ю', 'З']) ring.append(elem('small', point));
    direction.style.transform = 'rotate(' + vector.azimuth_deg + 'deg)';
    ring.append(direction);
    const heading = elem('h3', 'Движение в ячейке участка · GSRM');
    summary.append(
      heading,
      elem('strong', fmt(vector.speed_mm_year) + ' мм/год'),
      elem('p', 'Азимут от севера по часовой стрелке · ' + fmt(vector.azimuth_deg, 1) + '°'),
    );
    const parts = elem('div', '');
    for (const [name, value] of [
      ['Восток', vector.east_mm_year],
      ['Север', vector.north_mm_year],
    ]) {
      if (Number.isFinite(value))
        parts.append(elem('p', name + ' · ' + (value > 0 ? '+' : '') + fmt(value) + ' мм/год'));
    }
    summary.append(parts);
    target.append(ring, summary);
  }
  function renderSavedMotion(t) {
    const b = t.boundary,
      g = t.gsrm,
      plate = t.plates.map((p) => p.name).join(' / ') || 'Не определена';
    const kpis = elem('div', '');
    kpis.className = 'kpis';
    kpis.id = 'savedPlates';
    $('plateDash').replaceChildren(elem('h2', 'Положение участка относительно границ плит'), kpis);
    cards('savedPlates', [
      ['Плита под участком', plate, 'PB2002'],
      ['До границы плит', fmt(b.distance_km, 1) + ' км', b.pair + ' · ' + b.label],
      ['Относительная скорость', fmt(b.relative_mm_year, 1) + ' мм/год', 'на ближайшей границе'],
      [
        'Скорость в ячейке',
        g ? fmt(g.speed_mm_year) + ' мм/год' : 'Нет данных',
        g ? 'GSRM · азимут ' + fmt(g.azimuth_deg, 1) + '°' : 'GSRM',
      ],
    ]);
    const arrow = elem('div', '');
    drawVector(arrow, g);
    $('plateDash').append(arrow);
    if (t.itrf)
      $('plateDash').append(
        elem(
          'p',
          'ITRF2020 · ' +
            t.itrf.reference +
            ' · ' +
            fmt(t.itrf.speed_mm_year) +
            ' мм/год · азимут ' +
            fmt(t.itrf.azimuth_deg) +
            '°',
        ),
      );
    $('plateDash').append(
      elem(
        'p',
        'Скорость на границе описывает движение плит относительно друг друга. Для направления в точке используется ближайшая ячейка GSRM. На карте выбора включите слой «Движение GSRM», чтобы увидеть стрелки.',
      ),
    );
  }
  const more = $('moreParams');
  function settings(visible) {
    more.setAttribute('aria-expanded', String(visible));
    more.textContent = visible ? 'Свернуть' : 'Настройки';
    if (more.offsetWidth)
      requestAnimationFrame(() => {
        if (visible) stage.scrollTop = stage.scrollHeight;
        else stage.scrollTop = 0;
      });
  }
  more.onclick = () => settings(more.getAttribute('aria-expanded') !== 'true');
  project.addEventListener(
    'invalid',
    (e) => {
      if (!e.target.offsetWidth && more.offsetWidth) settings(true);
    },
    true,
  );
  $('back').onclick = () => open(defaultPanel, true);
  $('editProject').onclick = () => open('editor', true);
  $('toDesign').onclick = () => open('designBrief', true);
  document.addEventListener('keydown', (e) => {
    if (
      e.defaultPrevented ||
      e.key !== 'Escape' ||
      document.querySelector('dialog[open]') ||
      document.body.classList.contains('map-open') ||
      state.drawing
    )
      return;
    if (current !== defaultPanel && !e.target.closest('input,select,textarea'))
      open(defaultPanel, true);
  });
  return { clear, ready, pending, result, edit };
})();
health();
pick(...pair());
fit();
