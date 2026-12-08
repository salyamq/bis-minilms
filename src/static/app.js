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
  // Profile tabs: links to #section; the server can ask for a tab after a failed form.
  document.querySelectorAll('[data-tabs]').forEach(list => {
    const tabs = [...list.querySelectorAll('[role="tab"]')];
    const panels = tabs.map(tab => document.getElementById(tab.getAttribute('aria-controls')));
    const show = (id, focus) => {
      tabs.forEach((tab, index) => {
        const selected = tab.getAttribute('aria-controls') === id;
        tab.setAttribute('aria-selected', String(selected));
        tab.tabIndex = selected ? 0 : -1;
        if (panels[index]) panels[index].hidden = !selected;
        if (selected && focus) tab.focus();
      });
    };
    const known = id => tabs.some(tab => tab.getAttribute('aria-controls') === id);
    const fromHash = () => location.hash.slice(1);
    const initial = [list.dataset.activeTab, fromHash()].find(known) || tabs[0].getAttribute('aria-controls');
    show(initial, false);
    tabs.forEach((tab, index) => {
      tab.addEventListener('click', event => {
        event.preventDefault();
        const id = tab.getAttribute('aria-controls');
        show(id, false);
        history.replaceState(null, '', `#${id}`);
      });
      tab.addEventListener('keydown', event => {
        if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
        const next = tabs[(index + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
        show(next.getAttribute('aria-controls'), true);
      });
    });
    window.addEventListener('hashchange', () => { if (known(fromHash())) show(fromHash(), false); });
  });
  // Settings opened from "Change password": focus the first password field.
  if (location.hash === '#password') {
    document.querySelector('#password input[type="password"]')?.focus();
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
