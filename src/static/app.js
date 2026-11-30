(() => {
  document.documentElement.classList.add('js-enabled');
  const themeSwitch = document.querySelector('[data-theme-switch]');
  if (themeSwitch) {
    const root = document.documentElement;
    themeSwitch.setAttribute('aria-pressed', String(root.dataset.theme === 'dark'));
    themeSwitch.addEventListener('click', () => {
      const dark = root.dataset.theme !== 'dark';
      root.dataset.theme = dark ? 'dark' : 'light';
      themeSwitch.setAttribute('aria-pressed', String(dark));
      try {
        localStorage.setItem('minilms-theme', root.dataset.theme);
      } catch (error) {}
    });
  }
  const editors = [...document.querySelectorAll('[data-edit-form]')];
  const dirtyForms = new Set();
  let submitting = false;
  const isDirty = () => dirtyForms.size > 0;
  editors.forEach(form => {
    const markDirty = () => {
      dirtyForms.add(form);
      const label = form.querySelector('[data-save-state]');
      if (label) {
        label.textContent = document.body.dataset.unsavedLabel;
        label.classList.add('unsaved');
      }
    };
    form.addEventListener('input', markDirty);
    form.addEventListener('change', markDirty);
    if (form.hasAttribute('data-unsaved')) markDirty();
  });
  document.querySelectorAll('form').forEach(form => {
    form.addEventListener('submit', event => {
      if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
        event.preventDefault();
        return;
      }
      if ([...dirtyForms].some(dirty => dirty !== form)
          && !window.confirm(document.body.dataset.unsavedConfirm)) {
        event.preventDefault();
        form.querySelectorAll('[data-auto-submit]').forEach(select => {
          select.value = select.dataset.initialValue;
        });
        return;
      }
      submitting = true;
    });
  });
  window.addEventListener('beforeunload', event => {
    if (isDirty() && !submitting) {
      event.preventDefault();
      event.returnValue = '';
    }
  });
  // Restore the guard when returning to a page from the browser's back/forward cache.
  window.addEventListener('pageshow', () => { submitting = false; });
  document.querySelectorAll('[data-auto-submit]').forEach(select => {
    select.dataset.initialValue = select.value;
    select.addEventListener('change', () => select.form.requestSubmit());
  });

  const serverTime = Date.parse(document.body.dataset.serverNow);
  const receivedAt = performance.now();
  let reloadPending = false;
  function refreshWhenSafe() {
    if (!isDirty() && !submitting && !document.hidden && !reloadPending) {
      reloadPending = true;
      window.location.reload();
    }
  }
  function updateCountdowns() {
    if (!Number.isFinite(serverTime)) return;
    const now = serverTime + performance.now() - receivedAt;
    let expired = false;
    document.querySelectorAll('[data-countdown]').forEach(element => {
      const seconds = Math.max(0, Math.ceil((Date.parse(element.dataset.countdown) - now) / 1000));
      element.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
      if (seconds === 0) expired = true;
    });
    if (expired) {
      document.querySelectorAll('.window-action button[type="submit"]').forEach(button => { button.disabled = true; });
      refreshWhenSafe();
    }
  }
  updateCountdowns();
  window.setInterval(updateCountdowns, 1000);
  if (document.querySelector('[data-auto-refresh]')) {
    window.setInterval(refreshWhenSafe, 20000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshWhenSafe(); });
  }
})();
