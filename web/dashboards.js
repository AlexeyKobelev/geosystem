'use strict';
// Все графики и показатели относятся к одной сохранённой оценке.
function renderDashboards(d) {
  const s = d.stats,
    p = d.project,
    v = d.forecast?.values;
  const url = (key) => '/v1/assessments/' + d.id + '/charts/' + key + '.png';
  $('historyScope').textContent =
    (p.polygon ? 'Выделенный район' : 'Радиус ' + fmt(p.radius_km) + ' км') +
    ' · ' +
    p.start_year +
    '–' +
    p.end_year +
    ' · магнитуда от ' +
    fmt(p.min_mw);
  cards('historyKpis', [
    ['Всего землетрясений', fmt(s.count), 'в выбранном районе'],
    [
      'С магнитудой от 6',
      fmt(s.m6_count),
      s.count ? probabilityLabel(s.m6_count / s.count) + ' от общего числа' : 'нет событий',
    ],
    ['Наибольшая магнитуда', fmt(s.maximum), 'среди этих событий'],
    [
      'Средняя глубина очага',
      s.mean_depth == null ? '—' : fmt(s.mean_depth, 1) + ' км',
      'от поверхности Земли',
    ],
  ]);
  const switches = $('switches');
  switches.replaceChildren();
  for (const [key, name] of [
    ['annual', 'По годам'],
    ['magnitude', 'Магнитуда'],
    ['depth', 'Глубина'],
  ]) {
    const b = elem('button', name);
    b.dataset.chart = key;
    b.onclick = () => {
      for (const item of switches.children) item.setAttribute('aria-pressed', String(item === b));
      const chart = d.charts[key];
      $('historyPlot').href = url(key);
      $('chartTitle').textContent = chart.layout.title.text;
      renderBars($('chartBody'), chart.data[0], key);
      $('sourceNote').textContent =
        key === 'annual'
          ? 'GEM до 2024 года, USGS с 2025 года. Смена источника влияет на число записей. * Наблюдения за часть года.'
          : key === 'depth'
            ? 'Учтены глубины от 0 до 700 км. Исключено записей — ' + fmt(s.excluded_depths) + '.'
            : 'Каждый интервал включает левую границу. Последний включает обе.';
    };
    switches.append(b);
  }
  switches.firstChild.click();
  const table = $('topEvents');
  table.replaceChildren();
  if (!d.strongest?.length)
    table.textContent = s.count
      ? 'Детализация появится после нового расчёта.'
      : 'По заданным условиям событий нет.';
  else {
    const row = (items, tag) => {
      const line = elem('div', '');
      line.append(...items.map((t) => elem(tag, t)));
      table.append(line);
    };
    row(['Год', 'Магнитуда', 'Глубина, км', 'До участка, км'], 'small');
    for (const e of d.strongest)
      row([e.year, fmt(e.magnitude), fmt(e.depth, 1), fmt(e.distance_km, 1)], 'span');
  }
  $('forecastScope').textContent = p.year + ' год' + (v ? ' · ячейка с участком' : '');
  $('futureGrid').hidden = !v;
  $('forecastNote').textContent = v
    ? 'Прогноз охватывает одну ячейку карты за весь календарный год. Процент показывает шанс хотя бы одного события с указанной магнитудой или выше. По этой оценке нельзя определить дату и место толчка.'
    : d.limitation || 'Прогноз недоступен.';
  $('probRows').replaceChildren();
  $('futureDetail').replaceChildren();
  if (!v) return;
  $('forecastPlot').href = url('probability');
  for (const [k, mw] of [
    ['m45', '4,5'],
    ['m50', '5,0'],
    ['m52', '5,2'],
    ['m6', '6,0'],
    ['m7', '7,0'],
  ]) {
    const prob = v['p_' + k],
      flag = k === 'm45' || v['mc_status_' + k] !== 'estimated_below_threshold';
    const b = elem('button', ''),
      track = elem('span', ''),
      bar = elem('i', '');
    b.dataset.threshold = k;
    bar.style.width = 100 * prob + '%';
    track.append(bar);
    b.append(
      elem('span', '≥ ' + mw + (flag ? ' *' : '')),
      track,
      elem('b', probabilityLabel(prob)),
    );
    b.onclick = () => {
      for (const item of $('probRows').children)
        item.setAttribute('aria-pressed', String(item === b));
      const panel = $('futureDetail');
      panel.replaceChildren(
        elem('h3', 'Магнитуда от ' + mw),
        elem('strong', probabilityLabel(prob)),
        elem('p', 'вероятность хотя бы одного такого события за ' + p.year + ' год'),
      );
      if (v[k + '_q50'] != null) {
        const values = elem('div', '');
        values.className = 'interval';
        values.append(
          elem('small', 'Медиана максимальной магнитуды'),
          elem('b', fmt(v[k + '_q50'])),
          elem('small', 'Диапазон прогноза · 90 %'),
          elem('b', fmt(v[k + '_lo90']) + ' – ' + fmt(v[k + '_hi90'])),
        );
        panel.append(
          values,
          elem(
            'p',
            'Если такое событие произойдёт, показана оценка наибольшей магнитуды за год. Медиана — середина распределения прогноза. Цель диапазона — охватить 90 % годовых максимумов в таких случаях.',
          ),
        );
      } else
        panel.append(
          elem('p', 'Для этого порога указана только вероятность. Расчёт магнитуды недоступен.'),
        );
      if (flag)
        panel.append(
          elem(
            'p',
            'Оценка справочная. Полнота регистрации событий для этого порога не подтверждена.',
          ),
        );
    };
    $('probRows').append(b);
  }
  watchChart($('probRows'));
  $('probRows').querySelector('[data-threshold="m6"]').click();
}

// Общая шкала начинается с нуля. Звёздочку у неполного года возвращает API.
function renderBars(box, series, key) {
  const preview = box.id === 'annualPreview';
  box.replaceChildren();
  if (!series?.x?.length || series.x.length !== series.y?.length) return;
  if (!series.y.some((value) => value > 0)) {
    box.append(elem('p', 'За выбранный период в этом диапазоне нет событий.'));
    return;
  }
  const peak = Math.max(1, ...series.y);
  const bars = document.createElement('div');
  bars.className = 'annual-bars';
  bars.dataset.chart = key;
  bars.setAttribute('role', 'list');
  bars.setAttribute(
    'aria-label',
    preview ? $('liveHeading').textContent : $('chartTitle').textContent,
  );
  const total = series.y.reduce((sum, n) => sum + n, 0);
  const detail = elem('div', '');
  detail.className = 'bar-info';
  const resetDetail = () => {
    detail.textContent = 'Всего на графике · ' + fmt(total);
  };
  resetDetail();
  const incomplete = series.x.some((year) => String(year).endsWith('*'));
  series.x.forEach((year, i) => {
    const count = series.y[i];
    const column = document.createElement('div');
    column.setAttribute('role', 'listitem');
    const bar = document.createElement('i');
    bar.style.setProperty('--delay', Math.min(i, 8) * 35 + 'ms');
    bar.style.height = (count / peak) * (preview ? 220 : 155) + 'px';
    if (String(year).endsWith('*')) bar.className = 'partial';
    column.append(elem('b', fmt(count)), bar, elem('span', String(year).replaceAll('.', ',')));
    if (!preview) {
      const label = String(year).replaceAll('.', ',');
      const unit = key === 'depth' ? ' км' : key === 'magnitude' ? ' Mw' : ' г.';
      const share = total
        ? ' · ' +
          (count / total).toLocaleString('ru-RU', { style: 'percent', maximumFractionDigits: 2 })
        : '';
      const text = label + unit + ' · ' + fmt(count) + ' из ' + fmt(total) + share;
      column.setAttribute('aria-label', text);
      column.tabIndex = i === series.x.length - 1 ? 0 : -1;
      column.onpointerenter = () => {
        detail.textContent = text;
      };
      column.onpointerleave = () => {
        if (!bars.contains(document.activeElement)) resetDetail();
        else
          detail.textContent =
            document.activeElement.getAttribute('aria-label') || detail.textContent;
      };
      column.onclick = () => column.focus({ preventScroll: true });
      column.onfocus = () => {
        for (const item of bars.children) item.tabIndex = item === column ? 0 : -1;
        detail.textContent = text;
      };
      column.onblur = resetDetail;
      column.onkeydown = (e) => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
        e.preventDefault();
        const target = {
          ArrowLeft: column.previousElementSibling,
          ArrowRight: column.nextElementSibling,
          Home: bars.firstElementChild,
          End: bars.lastElementChild,
        }[e.key];
        target?.focus();
      };
    }
    bars.append(column);
  });
  if (!preview)
    box.append(
      elem(
        'small',
        {
          annual: 'Число событий · год',
          depth: 'Число событий · глубина, км',
          magnitude: 'Число событий · магнитуда Mw',
        }[key],
      ),
    );
  box.append(bars);
  if (!preview) box.append(detail);
  if (preview && incomplete) box.append(elem('small', '* Неполный год наблюдений'));
  watchChart(box);
  requestAnimationFrame(() => {
    if (bars.scrollWidth > bars.clientWidth) {
      if (preview) bars.tabIndex = 0;
      bars.scrollLeft = bars.scrollWidth;
    }
  });
}

// Наблюдаем постоянные контейнеры, чтобы скрытый отчёт не запускал анимацию.
const chartObserver =
  typeof IntersectionObserver === 'function'
    ? new IntersectionObserver(
        (entries) => {
          for (const entry of entries) {
            const el = entry.target;
            if (entry.intersectionRatio >= 0.25) el.classList.add('chart-visible');
            else if (!entry.isIntersecting) el.classList.remove('chart-visible');
          }
        },
        { threshold: [0, 0.25] },
      )
    : null;
function watchChart(box) {
  if (!chartObserver) return;
  chartObserver.unobserve(box);
  box.classList.remove('chart-visible');
  chartObserver.observe(box);
}
