'use strict';
(() => {
  const panel = document.querySelector('.mapcard');
  const expand = $('expand');
  const siblings = document.querySelectorAll(
    'header, aside, .heading, #tray, .observations, #out, #dock',
  );
  function resizePanel(open) {
    panel.classList.toggle('expanded', open);
    document.body.classList.toggle('map-open', open);
    for (const node of siblings) node.inert = open;
    expand.setAttribute('aria-pressed', String(open));
    expand.title = open ? 'Свернуть карту (Esc)' : 'Развернуть карту';
    expand.setAttribute('aria-label', expand.title);
    expand
      .querySelector('path')
      .setAttribute(
        'd',
        open ? 'M9 4v5H4m11-5v5h5M9 20v-5H4m11 5v-5h5' : 'M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5',
      );
    expand.focus({ preventScroll: true });
  }
  expand.onclick = () => resizePanel(!panel.classList.contains('expanded'));
  document.addEventListener('keydown', (e) => {
    if (!e.defaultPrevented && e.key === 'Escape' && panel.classList.contains('expanded')) {
      e.preventDefault();
      resizePanel(false);
    }
  });
  new ResizeObserver(() => {
    if ($('map').clientWidth) map.invalidateSize({ debounceMoveend: true });
  }).observe($('map'));
})();

// Закрываем только если и начало, и конец клика были за границей окна.
for (const dialog of document.querySelectorAll('dialog')) {
  let startedOutside = false;
  function outside(e) {
    const r = dialog.getBoundingClientRect();
    return (
      e.target === dialog &&
      (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
    );
  }
  dialog.addEventListener('pointerdown', (e) => {
    startedOutside = e.button === 0 && outside(e);
  });
  dialog.addEventListener('click', (e) => {
    if (startedOutside && outside(e)) dialog.close();
    startedOutside = false;
  });
}

(() => {
  const picker = document.querySelector('.layer-picker'),
    toggle = $('layerButton'),
    list = $('layerList');
  function openLayers(open) {
    toggle.setAttribute('aria-expanded', String(open));
    list.hidden = !open;
  }
  toggle.onclick = () => openLayers(list.hidden);
  document.addEventListener(
    'pointerdown',
    (e) => {
      if (!picker.contains(e.target)) openLayers(false);
    },
    true,
  );
  document.addEventListener('focusin', (e) => {
    if (!picker.contains(e.target)) openLayers(false);
  });
  document.addEventListener(
    'keydown',
    (e) => {
      if (e.key === 'Escape' && !list.hidden) {
        e.preventDefault();
        openLayers(false);
        toggle.focus();
        return;
      }
      if (!picker.contains(e.target) || !['ArrowDown', 'ArrowUp'].includes(e.key)) return;
      e.preventDefault();
      openLayers(true);
      const options = [...list.querySelectorAll('button')].filter(
        (el) => el.getClientRects().length,
      );
      const i = options.indexOf(e.target),
        step = e.key === 'ArrowDown' ? 1 : -1;
      options[
        i < 0 ? (step === 1 ? 0 : options.length - 1) : (i + step + options.length) % options.length
      ].focus();
    },
    true,
  );
})();
