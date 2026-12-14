(() => {
  const shell = document.querySelector('[data-portal]');
  if (!shell) return;
  const content = shell.querySelector('[data-portal-content]');
  const signal = shell.querySelector('[data-portal-signal]');
  const clock = shell.querySelector('[data-portal-clock]');
  const formatter = new Intl.DateTimeFormat(document.documentElement.lang, {
    timeZone: 'America/Los_Angeles', hour: 'numeric', minute: '2-digit', second: '2-digit', timeZoneName: 'short'
  });
  let revision = shell.dataset.revision;
  let timer, request, generation = 0, delay = 4000, revoked = false;

  function setSignal(state) {
    if (signal.dataset.connection === state) return;
    signal.dataset.connection = state;
    signal.textContent = shell.dataset[state];
  }

  function syncClock(timestamp) {
    const instant = new Date(timestamp * 1000);
    clock.dateTime = instant.toISOString();
    clock.textContent = formatter.format(instant);
  }

  function reconcile(status) {
    if (shell.dataset.cartReference && typeof BoardCart !== 'undefined') {
      BoardCart.reconcile(shell.dataset.cartReference, status).catch(() => {});
    }
  }

  function schedule(ms) {
    clearTimeout(timer);
    if (!document.hidden && !revoked) timer = setTimeout(sync, ms);
  }

  async function sync() {
    if (revoked || document.hidden || request) return;
    const current = ++generation;
    const controller = new AbortController();
    request = controller;
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(shell.dataset.sync + '?revision=' + encodeURIComponent(revision), {
        cache: 'no-store', credentials: 'same-origin', signal: controller.signal
      });
      if (current !== generation || document.hidden) return;
      if (response.status === 404) {
        revoked = true;
        setSignal('unavailable');
        content.replaceChildren();
        shell.querySelector('[data-portal-time]').hidden = true;
        return;
      }
      if (!response.ok) throw new Error('sync');
      const next = await response.json();
      if (current !== generation || document.hidden) return;
      if (next.revision !== revision && typeof next.html === 'string') {
        const active = document.activeElement;
        const href = content.contains(active) && active.matches('a') ? active.getAttribute('href') : null;
        const wasPayment = content.contains(active) && active.matches('form button');
        content.innerHTML = next.html;
        if (href) [...content.querySelectorAll('a')].find(link => link.getAttribute('href') === href)?.focus();
        else if (wasPayment) content.querySelector('form button')?.focus();
        revision = next.revision;
      }
      syncClock(next.timestamp);
      setSignal('live');
      reconcile(next.status);
      delay = 4000;
    } catch {
      if (current === generation && !document.hidden) {
        setSignal('reconnect');
        delay = Math.min(delay * 2, 15000);
      }
    } finally {
      clearTimeout(timeout);
      if (current === generation) {
        request = undefined;
        schedule(delay);
      }
    }
  }

  function pause() {
    clearTimeout(timer);
    generation++;
    request?.abort();
    request = undefined;
    if (!revoked) setSignal('paused');
  }

  function resume() {
    if (!revoked && !document.hidden) {
      delay = 4000;
      schedule(0);
    }
  }

  document.addEventListener('visibilitychange', () => document.hidden ? pause() : resume());
  window.addEventListener('online', resume);
  window.addEventListener('focus', resume);
  window.addEventListener('offline', () => { if (!document.hidden && !revoked) setSignal('reconnect'); });
  window.addEventListener('pagehide', pause);
  window.addEventListener('pageshow', resume);
  syncClock(Number(shell.dataset.timestamp));
  reconcile(shell.dataset.cartStatus);
  resume();
})();
