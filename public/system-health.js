(() => {
  const panel = document.querySelector('[data-system-refresh]');
  if (!panel) return;
  let updating = false;
  setInterval(async () => {
    if (document.hidden || updating) return;
    updating = true;
    try {
      const response = await fetch(panel.dataset.systemRefresh + '&lang=' + encodeURIComponent(document.documentElement.lang),
        { credentials: 'same-origin', cache: 'no-store', redirect: 'error' });
      if (response.ok) panel.innerHTML = await response.text();
    } catch { /* Keep the latest displayed sample when a refresh is unavailable. */ }
    finally { updating = false; }
  }, 15000);
})();
