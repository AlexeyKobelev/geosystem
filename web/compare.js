'use strict';
// В памяти вкладки остаются только ссылки на расчёты. Исходные данные берём с сервера.
const portfolio = (() => {
  const key = 'geo.compare.v1',
    pins = L.layerGroup().addTo(map);
  let chosen = [],
    current = null,
    pending = false,
    generation = 0,
    loading = true;
  const mode = (open) => {
    if (open) desk?.edit();
    $('tray').hidden = !open;
    $('toggleCompare').setAttribute('aria-expanded', String(open));
    if (open) pins.addTo(map);
    else pins.remove();
  };
  const coord = (p) => fmt(p.latitude, 5) + '°, ' + fmt(p.longitude, 5) + '°';
  const same = (p, q) =>
    Math.abs(p.latitude - q.latitude) < 1e-6 &&
    Math.abs(((p.longitude - q.longitude + 540) % 360) - 180) < 1e-6;
  const has = (id) => chosen.some((a) => a.id === id);
  const notice = (t) => {
    $('trayStatus').textContent = t;
  };
  function action(txt, fn) {
    const el = elem('button', txt);
    el.type = 'button';
    el.onclick = fn;
    return el;
  }
  function status() {
    $('saveLabel').textContent = has(current?.id) ? 'В сравнении ✓' : 'В сравнение';
    $('addSaved').title = has(current?.id) ? 'Показать список сравнения' : 'Добавить в сравнение';
    $('addSaved').setAttribute('aria-label', $('addSaved').title);
    $('addSaved').hidden =
      !current?.impact ||
      !document.querySelector('main.has-result') ||
      document.querySelector('main').dataset.view === 'editor';
    $('trayCount').textContent = chosen.length ? ' · ' + chosen.length : '';
    $('clearTray').hidden = !chosen.length;
    $('openCompare').disabled = chosen.length < 2 || pending || loading;
    $('savePoint').disabled = chosen.length >= 5 || pending || loading;
    $('savePoint').textContent = pending ? 'Выполняется расчёт…' : '+ Добавить точку с карты';
    $('openCompare').textContent = 'Сравнить' + (chosen.length ? ' · ' + chosen.length : '');
    $('trayHint').textContent =
      chosen.length === 5
        ? 'Достигнут предел в пять площадок. Удалите одну, чтобы добавить другую.'
        : (chosen.length
            ? 'Выберите следующую точку и задайте ей название. '
            : 'Поставьте маркер, задайте название и тип объекта. ') +
          'Для сравнения нужны 2–5 точек одного типа с одинаковой датой и годом прогноза.';
    for (const btn of document.querySelectorAll('[data-compare-id]')) {
      btn.textContent = has(btn.dataset.compareId) ? 'Убрать' : 'В сравнение';
    }
  }
  function render() {
    const list = $('picked');
    list.replaceChildren();
    pins.clearLayers();
    chosen.forEach(({ project: p }, i) => {
      const item = elem('div', ''),
        center = action('', () => {
          desk.edit();
          map.setView([p.latitude, p.longitude], Math.max(map.getZoom(), 8));
          $('stage').scrollTop = 0;
        });
      center.title = 'Показать на карте';
      const name = elem('span', '');
      name.append(elem('b', p.name), elem('small', coord(p)));
      center.append(elem('strong', i + 1), name);
      const remove = action('×', () => drop(i));
      remove.setAttribute('aria-label', 'Убрать ' + p.name);
      item.append(center, remove);
      list.append(item);
      const pin = L.marker([p.latitude, p.longitude], {
        interactive: false,
        zIndexOffset: 1200,
        icon: L.divIcon({
          className: 'compare-index',
          html: String(i + 1),
          iconSize: [24, 24],
          iconAnchor: [-9, 28],
        }),
      });
      pins.addLayer(pin);
    });
    status();
    try {
      sessionStorage.setItem(key, JSON.stringify(chosen.map((d) => d.id)));
    } catch {}
  }
  function drop(index) {
    chosen.splice(index, 1);
    generation++;
    notice('');
    render();
  }
  function checkPoint(p = site()) {
    let text = loading
      ? 'Дождитесь загрузки списка.'
      : chosen.length >= 5
        ? 'Можно сравнить до пяти площадок.'
        : chosen.some((d) => same(d.project, p))
          ? 'Точка уже в списке. Переместите маркер или уберите предыдущую оценку этой точки.'
          : '';
    notice(text);
    return !text;
  }
  function add(d, fromMap = false) {
    if (!d.impact) {
      notice('Откройте прежнюю оценку и повторите расчёт.');
      return false;
    }
    if (!checkPoint(d.project)) return false;
    chosen.push({ id: d.id, project: d.project });
    generation++;
    mode(true);
    render();
    if (fromMap) {
      desk.clear();
      clearZones();
      if (fields.name.value === d.project.name && chosen.length < 5) {
        fields.name.value = 'Площадка ' + String(chosen.length + 1).padStart(2, '0');
      }
    }
    notice('Сохранено в истории и добавлено в список.');
    return true;
  }
  function saving(flag) {
    pending = flag;
    status();
    if (flag) notice('Сохраняем площадку…');
  }
  $('toggleCompare').onclick = () => mode($('tray').hidden);
  $('clearTray').onclick = () => {
    chosen = [];
    generation++;
    render();
    notice('Список очищен. Расчёты остались в истории.');
  };
  $('fromRecent').onclick = () => $('recent').click();
  $('addSaved').onclick = () => {
    mode(true);
    if (!has(current.id)) add(current);
    $('stage').scrollTop = 0;
  };
  function historyRow(list, button, item) {
    const row = elem('div', '');
    row.className = 'history-choice';
    const select = action('', async () => {
      $('historyInfo').textContent = '';
      const i = chosen.findIndex((d) => d.id === item.id);
      if (i !== -1) {
        drop(i);
        $('historyInfo').textContent = 'В списке площадок — ' + chosen.length;
        return;
      }
      select.disabled = true;
      try {
        const d = await request('/v1/assessments/' + item.id);
        const ok = add(d);
        $('historyInfo').textContent = ok
          ? 'Добавлено. Площадок в списке — ' + chosen.length
          : $('trayStatus').textContent;
      } catch (e) {
        $('historyInfo').textContent = e.message;
      } finally {
        select.disabled = false;
      }
    });
    select.dataset.compareId = item.id;
    select.textContent = has(item.id) ? 'Убрать' : 'В сравнение';
    row.append(button, select);
    list.append(row);
  }
  const basis = { survey: 'изыскания', grid: 'сетка USGS', none: 'нет данных' };
  const g = (value) => (value > 0 && value < 0.0001 ? '<0,0001' : fmt(value, 4)) + ' g';
  function result(d) {
    current = d;
    status();
    const box = $('impactDash'),
      imp = d.impact;
    box.hidden = !imp;
    box.replaceChildren();
    if (!imp) return;
    const heading = elem('div', '');
    heading.className = 'row';
    heading.append(elem('h2', 'Сотрясения на площадке'), elem('small', imp.method));
    box.append(
      heading,
      elem(
        'p',
        'Радиус ' +
          imp.radius_km +
          ' км · ' +
          imp.start_year +
          '–' +
          imp.end_year +
          ' гг. · Подходит событий — ' +
          imp.qualifying +
          ' · За пределами расчёта — ' +
          (imp.omitted + imp.large),
      ),
    );
    if (imp.open_years?.length)
      box.append(
        elem(
          'p',
          'Наблюдения за ' +
            imp.open_years.join(', ') +
            ' г. неполные. События без сопоставимой Mw исключены (' +
            imp.unknown_mw +
            ').',
        ),
      );
    const notice = elem('div', '');
    notice.className = 'impact-advice';
    notice.append(
      elem('b', imp.events.length ? 'Что учесть в проекте' : 'Оценка недоступна'),
      elem('p', imp.message),
    );
    if (imp.events.length) {
      const controls = elem('div', '');
      controls.className = 'impact-select';
      const select = elem('select', '');
      select.setAttribute('aria-label', 'Землетрясение для повтора');
      imp.events.forEach((e, i) =>
        select.append(
          new Option(
            i +
              1 +
              '. ' +
              e.year +
              ' г. · Mw ' +
              fmt(e.mw, 3) +
              ' · ' +
              fmt(e.distance_km, 1) +
              ' км до очага',
            i,
          ),
        ),
      );
      const title = elem('label', 'Повторение события');
      title.append(select);
      const desc = elem('span', '');
      controls.append(title, desc);
      const grid = elem('div', '');
      grid.className = 'impact-grid';
      select.onchange = () => {
        const e = imp.events[+select.value];
        desc.textContent =
          e.source +
          ' · ' +
          coord(e) +
          ' · Глубина ' +
          fmt(e.depth_km, 1) +
          ' км · До эпицентра ' +
          fmt(e.epicentral_km, 1) +
          ' км · Vs30 ' +
          fmt(imp.vs30) +
          ' м/с (' +
          basis[imp.basis] +
          ')';
        grid.replaceChildren();
        for (const [k, name] of Object.entries({
          pga: 'Пиковое ускорение · PGA',
          sa02: 'Спектральное · Sa (0,2 с)',
          sa1: 'Спектральное · Sa (1,0 с)',
        })) {
          const range = e.values[k],
            cell = elem('div', '');
          cell.append(
            elem('span', name),
            elem('strong', g(range.median)),
            elem('small', 'Разброс от ' + g(range.low) + ' до ' + g(range.high)),
          );
          grid.append(cell);
        }
      };
      select.onchange();
      box.append(
        controls,
        grid,
        elem(
          'p',
          'Показаны медианы и диапазон ±1σ в логарифмической шкале. Ускорения даны в долях g, затухание для Sa — 5 %. В списке до трёх событий с наибольшей медианой PGA. Совет относится к первому событию.',
        ),
      );
    }
    box.append(notice, elem('p', imp.window + ' ' + imp.limits));
  }
  function comparison(data) {
    const body = $('compareBody');
    body.replaceChildren();
    const banner = elem('div', '');
    banner.className = 'compare-banner';
    const winner = data.rows.find((r) => r.id === data.winner);
    banner.append(
      elem('h3', winner ? 'Для дальнейших изысканий · ' + winner.name : 'Выбор требует уточнения'),
      elem('p', data.message),
    );
    for (const reason of data.reasons) banner.append(elem('p', reason));
    const scroll = elem('div', '');
    scroll.className = 'compare-scroll';
    scroll.tabIndex = 0;
    const table = elem('table', ''),
      head = table.createTHead().insertRow(),
      rows = table.createTBody();
    head.append(elem('th', 'Показатель'));
    data.rows.forEach((r, i) => {
      const cell = elem('th', '');
      cell.append(elem('b', i + 1 + '. ' + r.name), elem('small', coord(r)));
      if (r.id === data.winner) cell.className = 'preferred';
      head.append(cell);
    });
    function row(label, render) {
      const tr = rows.insertRow();
      tr.append(elem('th', label));
      for (const r of data.rows) {
        const cell = tr.insertCell();
        const val = render(r);
        if (val instanceof Node) cell.append(val);
        else cell.textContent = val;
      }
    }
    row('Оценка', (r) => r.restriction || r.title);
    row('Объект и дата', (r) => {
      const title = [...fields.building_type.options].find((x) => x.value === r.kind)?.textContent;
      return title + ' · ' + r.as_of.split('-').reverse().join('.') + ' · Прогноз ' + r.year;
    });
    for (const [key, name] of Object.entries(data.criteria)) {
      const max = Math.max(...data.rows.map((r) => r.metrics[key] || 0));
      row(name, (r) => {
        const val = r.metrics[key],
          valBox = elem('b', r.formatted[key]);
        if (val != null) {
          const track = elem('div', '');
          track.className = 'compare-track';
          const bar = elem('div', '');
          bar.style.width = (max ? (100 * val) / max : 0) + '%';
          track.append(bar);
          valBox.append(track);
        }
        return valBox;
      });
    }
    row('Грунтовые условия', (r) => r.ground);
    row('Период и радиус', (r) => r.period + ' гг. · ' + data.radius_km + ' км');
    row('События Mw ≥ 6', (r) => r.m6);
    row(
      'Учтено из Mw ≥ 5,5',
      (r) =>
        r.count +
        ' из ' +
        (r.eligible + r.missing + r.large) +
        '  ·  Mw > 7,5 вне расчёта — ' +
        r.large,
    );
    row('Что сделать', (r) => r.action);
    row('Отчёт', (r) => {
      const a = elem('a', 'Открыть PDF ↗');
      a.href = r.report_url;
      a.target = '_blank';
      a.rel = 'noopener';
      return a;
    });
    table.style.minWidth = 145 + data.rows.length * 183 + 'px';
    scroll.append(table);
    body.append(
      banner,
      elem(
        'p',
        'Каждая строка имеет свою шкалу. Меньшее значение предпочтительно. Вероятность относится к одному году в ячейке. Ускорения даны в долях g.',
      ),
      scroll,
      elem(
        'p',
        'Условие выбора — вариант не хуже остальных по четырём показателям, лучше хотя бы по одному для каждой пары и не добавляет ограничений или пробелов в данных. ' +
          data.note,
      ),
    );
  }
  let exportIds = [];
  $('openCompare').onclick = async () => {
    const ids = chosen.map((s) => s.id),
      gen = generation;
    $('openCompare').disabled = true;
    notice('');
    try {
      const data = await post('comparisons', { ids });
      if (gen !== generation) return;
      exportIds = ids;
      comparison(data);
      $('compareError').textContent = '';
      $('compareDialog').showModal();
      $('compareDialog').scrollTop = 0;
    } catch (e) {
      notice(e.message);
    } finally {
      status();
    }
  };
  $('comparePDF').onclick = async () => {
    $('comparePDF').disabled = true;
    try {
      const r = await fetch('/v1/comparisons/report.pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: exportIds }),
      });
      if (!r.ok) throw Error('Не удалось создать отчёт. Повторите сравнение.');
      const a = elem('a', '');
      a.href = URL.createObjectURL(await r.blob());
      a.download = 'GeoSystem_Comparison.pdf';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    } catch (e) {
      $('compareError').textContent = e.message;
    } finally {
      $('comparePDF').disabled = false;
    }
  };
  $('closeCompare').onclick = () => $('compareDialog').close();
  async function restore() {
    try {
      const ids = JSON.parse(sessionStorage.getItem(key) || '[]');
      if (!Array.isArray(ids) || !ids.length) return;
      const saved = await Promise.allSettled(
        ids
          .slice(0, 5)
          .filter((i) => /^[a-f0-9]{32}$/.test(i))
          .map((id) => request('/v1/assessments/' + id)),
      );
      chosen = saved
        .filter((d) => d.status === 'fulfilled' && d.value.impact)
        .map(({ value: d }) => ({ id: d.id, project: d.project }));
      if (chosen.length) mode(true);
      if (chosen.length !== ids.length) notice('Не все расчёты доступны. Проверьте историю.');
    } catch {
    } finally {
      loading = false;
      render();
    }
  }
  $('savePoint').onclick = () => project.requestSubmit($('saveForCompare'));
  restore();
  return { result, add, historyRow, saving, checkPoint };
})();
