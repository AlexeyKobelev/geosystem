// Выполняется до первого отображения страницы, в том числе без доступа к хранилищу.
(() => {
  const key = 'geosystem.theme';
  const system = matchMedia('(prefers-color-scheme: dark)');
  let choice = null;
  try {
    choice = localStorage.getItem(key);
  } catch {}
  const update = () => {
    const mode = ['light', 'dark'].includes(choice) ? choice : system.matches ? 'dark' : 'light';
    document.documentElement.dataset.theme = mode;
    document
      .querySelectorAll('[data-mode]')
      .forEach((button) =>
        button.setAttribute('aria-pressed', String(button.dataset.mode === mode)),
      );
  };
  update();
  system.addEventListener('change', update);
  window.addEventListener('storage', (e) => {
    if (e.key === key || e.key === null) {
      choice = e.newValue;
      update();
    }
  });
  document.addEventListener('DOMContentLoaded', () => {
    update();
    for (const button of document.querySelectorAll('[data-mode]'))
      button.onclick = () => {
        choice = button.dataset.mode;
        update();
        try {
          localStorage.setItem(key, choice);
        } catch {}
      };
  });
})();
