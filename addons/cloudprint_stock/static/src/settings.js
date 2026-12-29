document.querySelector('#cp-connect')?.addEventListener('submit', event => {
  const form = event.currentTarget;
  const name = 'cloudprint_' + crypto.getRandomValues(new Uint32Array(2)).join('_');
  const tab = window.open('', name);
  if (!tab) {
    form.target = '_blank';
    return;
  }
  tab.opener = null;
  form.target = name;
  const timer = setInterval(() => {
    if (!tab.closed) return;
    clearInterval(timer);
    location.replace('/cloudprint/connect/return?company=' + encodeURIComponent(form.elements.company.value));
  }, 500);
  setTimeout(() => clearInterval(timer), 600000);
});

(() => {
  let listId = 0;
  function enhanceSelect(wrapper) {
    const select = wrapper.querySelector('select');
    const button = wrapper.querySelector('.cp-select-trigger');
    const value = button.querySelector('.cp-select-value');
    const list = wrapper.querySelector('[role="listbox"]');
    // Keep the native field usable without Popover support and for normal form submissions.
    if (!list.showPopover) return () => {};
    list.id = `cp-language-list-${++listId}`;
    button.setAttribute('aria-controls', list.id);
    const options = Array.from(select.options);
    const rows = options.map((option, index) => {
      const row = document.createElement('span');
      row.id = `${list.id}-${index}`;
      row.setAttribute('role', 'option');
      const name = document.createElement('bdi');
      name.lang = option.lang;
      row.append(name);
      list.append(row);
      row.addEventListener('click', () => commit(index));
      return row;
    });
    let listeners;
    let active = select.selectedIndex;
    let search = '';
    let typedAt = 0;

    function refresh() {
      const selected = options[select.selectedIndex];
      const displayed = selected.value === 'auto' && select.dataset.auto
        ? options.find(option => option.value === select.dataset.auto) : selected;
      value.textContent = displayed.textContent;
      value.lang = displayed.lang;
      button.setAttribute('aria-label', select.getAttribute('aria-label'));
      list.setAttribute('aria-label', select.getAttribute('aria-label'));
      rows.forEach((row, i) => {
        row.firstChild.textContent = options[i].textContent;
        row.setAttribute('aria-selected', String(i === select.selectedIndex));
      });
    }

    function highlight(index) {
      rows[active].classList.remove('cp-active');
      active = index;
      rows[active].classList.add('cp-active');
      button.setAttribute('aria-activedescendant', rows[active].id);
      rows[active].scrollIntoView({block: 'nearest'});
    }

    function position() {
      const rect = button.getBoundingClientRect();
      if (rect.bottom <= 0 || rect.top >= document.documentElement.clientHeight) { close(); return; }
      const gap = 6;
      const edge = 8;
      const below = document.documentElement.clientHeight - rect.bottom - edge - gap;
      const above = rect.top - edge - gap;
      const upward = below < 280 && above > below;
      const width = Math.min(Math.max(250, rect.width), document.documentElement.clientWidth - 2 * edge);
      const rtl = getComputedStyle(button).direction === 'rtl';
      const left = rtl ? rect.right - width : rect.left;
      list.style.width = `${width}px`;
      list.style.left = `${Math.max(edge, Math.min(left, document.documentElement.clientWidth - width - edge))}px`;
      list.style.maxHeight = `${Math.max(44, Math.min(290, upward ? above : below))}px`;
      list.style.top = upward ? 'auto' : `${rect.bottom + gap}px`;
      list.style.bottom = upward ? `${document.documentElement.clientHeight - rect.top + gap}px` : 'auto';
    }

    function open() {
      if (listeners) return;
      listeners = new AbortController();
      const {signal} = listeners;
      button.focus({preventScroll: true});
      list.showPopover();
      position();
      if (!listeners) return;
      button.setAttribute('aria-expanded', 'true');
      highlight(select.selectedIndex);
      const dismissOutside = event => { if (!wrapper.contains(event.target)) close(); };
      document.addEventListener('pointerdown', dismissOutside, {capture: true, signal});
      document.addEventListener('focusin', dismissOutside, {signal});
      window.addEventListener('resize', position, {signal});
      document.addEventListener('scroll', event => { if (!list.contains(event.target)) position(); }, {capture: true, signal});
    }

    function close() {
      if (!listeners) return;
      listeners.abort();
      listeners = null;
      list.hidePopover();
      button.setAttribute('aria-expanded', 'false');
      button.removeAttribute('aria-activedescendant');
      search = '';
    }

    function commit(index) {
      close();
      if (select.selectedIndex !== index) {
        select.selectedIndex = index;
        select.dispatchEvent(new Event('change', {bubbles: true}));
      }
      button.focus({preventScroll: true});
    }

    list.addEventListener('mousedown', event => { if (event.target.closest('[role=option]')) event.preventDefault(); });
    button.addEventListener('click', () => listeners ? close() : open());
    button.addEventListener('keydown', event => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
      if (event.key === 'Tab') { if (listeners) commit(active); return; }
      if (event.key === 'Escape') {
        if (listeners) { event.preventDefault(); event.stopPropagation(); close(); }
        return;
      }
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        if (listeners) commit(active); else open();
        return;
      }
      const step = {ArrowDown: 1, ArrowUp: -1};
      if (Object.hasOwn(step, event.key) || event.key === 'Home' || event.key === 'End') {
        event.preventDefault();
        const wasOpen = Boolean(listeners);
        open();
        if (event.key === 'Home') highlight(0);
        else if (event.key === 'End') highlight(rows.length - 1);
        else if (wasOpen) highlight(Math.max(0, Math.min(rows.length - 1, active + step[event.key])));
      } else if (event.key.length === 1) {
        event.preventDefault();
        open();
        const now = performance.now();
        search = (now - typedAt < 700 ? search : '') + event.key.toLowerCase();
        typedAt = now;
        const found = options.findIndex(option => option.textContent.toLowerCase().startsWith(search) || option.value.startsWith(search));
        if (found >= 0) highlight(found);
      }
    });
    select.addEventListener('change', refresh);
    refresh();
    select.hidden = true;
    button.hidden = false;
    list.hidden = false;
    return refresh;
  }

  const ui = document.querySelector('#cp-ui-language');
  ui.addEventListener('change', () => ui.form.requestSubmit());
  ui.form.querySelector('button').hidden = true;
  const control = document.querySelector('#cp-select-control');
  for (const select of document.querySelectorAll('select[aria-label]')) {
    const wrapper = document.createElement('span');
    wrapper.className = 'cp-select';
    select.before(wrapper);
    wrapper.append(select, control.content.cloneNode(true));
    enhanceSelect(wrapper);
  }
})();
