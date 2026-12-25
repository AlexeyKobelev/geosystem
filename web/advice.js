'use strict';
function renderAdvice(d) {
  const advice = d.advice?.site ? d.advice : null;
  $('advice').hidden = !advice;
  $('status').hidden = !!advice;
  $('status').textContent = advice
    ? ''
    : 'Архивная оценка. Повторите расчёт, чтобы получить новое задание на проектирование. Старое заключение доступно в PDF.';
  if (!advice) {
    if (d.advice?.verdict === 'stop' || d.advice?.tasks?.some((t) => t.key === 'resolve'))
      $('status').textContent +=
        ' В прежнем заключении указано ограничение. ' + (d.advice.position || '');
    return;
  }
  const { site, restriction } = advice;
  $('advice').dataset.outcome = site.code;
  const notice = $('projectLimit');
  notice.hidden = !restriction;
  notice.replaceChildren();
  if (restriction) {
    notice.append(
      elem('b', restriction.title),
      elem('p', restriction.detail),
      elem('p', restriction.action),
    );
  }
  $('siteProfile').replaceChildren(
    ...site.profile.map(({ label, value }) => {
      const cell = elem('div', '');
      cell.append(elem('small', label), elem('strong', value));
      return cell;
    }),
  );
  $('decisionStage').textContent = advice.stage;
  $('decisionHeadline').textContent = site.title;
  $('decisionNow').textContent = restriction
    ? 'Оценка участка не отменяет ограничений по текущему проекту.'
    : site.next;
  $('decisionPosition').textContent = advice.position;
  $('decisionScope').textContent = advice.scope;
  $('decisionCheck').textContent = advice.checkpoint;
  for (const name of ['limitations', 'warnings']) {
    const list = $(name);
    list.replaceChildren();
    for (const entry of advice[name]) {
      list.append(elem('li', entry.text));
    }
    list.parentElement.hidden = !advice[name].length;
  }
  $('decisionNotes').hidden = !advice.warnings.length && !advice.limitations.length;
  const grid = $('designCards');
  grid.replaceChildren();
  for (const item of advice.design) {
    const tile = elem('article', '');
    const paragraph = elem('p', '');
    // Старые записи содержат действие и пояснение в отдельных полях.
    const text = item.recommendation || [item.action, item.reason].filter(Boolean).join(' ');
    const metric =
      /(?:Vs30|Mw\s*≥)\s*\d+(?:[.,]\d+)?(?: м\/с)?|\d+(?:[.,]\d+)? (?:%|м\/с|км)(?![а-я])/gu;
    let start = 0;
    for (const match of text.matchAll(metric)) {
      paragraph.append(text.slice(start, match.index), elem('strong', match[0]));
      start = match.index + match[0].length;
    }
    paragraph.append(text.slice(start));
    const output = elem('div', '');
    output.className = 'deliverable';
    output.append(elem('b', 'Результат'), elem('span', item.result));
    tile.append(elem('small', item.owner), elem('h4', item.title), paragraph, output);
    grid.append(tile);
  }
}
