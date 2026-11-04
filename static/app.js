(() => {
  document.documentElement.classList.add('js-enabled');
  const editors = [...document.querySelectorAll('[data-edit-form]')];
  const dirtyForms = new Set();
  let submitting = false;
  const isDirty = () => dirtyForms.size > 0;
  editors.forEach(form => {
    const markDirty = () => {
      dirtyForms.add(form);
      const label = form.querySelector('[data-save-state]');
      if (label) {
        label.textContent = 'Unsaved changes';
        label.classList.add('unsaved');
      }
    };
    form.addEventListener('input', markDirty);
    form.addEventListener('change', markDirty);
    if (form.hasAttribute('data-unsaved')) markDirty();
  });
  document.querySelectorAll('form').forEach(form => {
    form.addEventListener('submit', event => {
      if ([...dirtyForms].some(dirty => dirty !== form)
          && !window.confirm('You have unsaved changes. Leave this page?')) {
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
