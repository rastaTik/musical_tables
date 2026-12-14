// Receipt pages load this shared store without loading the storefront app.
const BoardCart = (() => {
  const storageKey = 'mt-board-cart';
  const paid = new Set(['awaiting_confirmation', 'confirmed', 'preparing', 'ready', 'out_for_delivery', 'setting_up', 'delivered', 'completed']);
  const terminal = new Set(['expired', 'cancelled', ...paid]);
  let memory = { items: [], date: '', pending: [], settled: [] };

  function read() {
    try {
      const stored = JSON.parse(localStorage.getItem(storageKey));
      if (Array.isArray(stored?.items) && Array.isArray(stored?.pending)) {
        const pending = stored.pending.filter(order => /^[0-9a-f]{24}$/.test(order.reference) && !('token' in order));
        const clean = { items: stored.items, date: stored.date, pending,
          settled: Array.isArray(stored.settled) ? stored.settled : [] };
        if (pending.length !== stored.pending.length) {
          try { localStorage.setItem(storageKey, JSON.stringify(clean)); }
          catch { /* Work with the sanitized cart in memory. */ }
        }
        return clean;
      }
    } catch { /* Fall back to memory when persistent storage is unavailable. */ }
    return memory;
  }

  function update(change) {
    const cart = read();
    change(cart);
    memory = cart;
    try { localStorage.setItem(storageKey, JSON.stringify(cart)); }
    catch { /* Keep the cart usable in this tab. */ }
    return cart;
  }

  function remember(order) {
    update(cart => {
      if (cart.settled.includes(order.reference) || cart.pending.some(entry => entry.reference === order.reference)) return;
      const items = order.items.map(item => ({ ...item,
        id: cart.items.find(line => line.sku === item.sku && line.variant === item.variant)?.id }));
      cart.pending.push({ ...order, items });
    });
  }

  async function reconcile(reference, knownStatus) {
    if (!read().pending.some(order => order.reference === reference)) return null;
    let status = knownStatus;
    if (!status) {
      const response = await fetch('/api/checkout', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'status', reference }) });
      if (response.status === 409) status = 'expired';
      else if (response.ok) ({ status } = await response.json());
      else return null;
    }
    if (!terminal.has(status)) return status;
    update(cart => {
      const order = cart.pending.find(entry => entry.reference === reference);
      if (!order) return;
      if (paid.has(status)) {
        const bought = new Map(order.items.map(item => [item.id, item.quantity]));
        cart.items = cart.items.map(item => ({ ...item, quantity: item.quantity - (bought.get(item.id) || 0) }))
          .filter(item => item.quantity > 0);
        if (!cart.items.length) cart.date = '';
      }
      cart.pending = cart.pending.filter(entry => entry.reference !== reference);
      cart.settled = [...cart.settled, reference].slice(-100);
    });
    return status;
  }

  return { storageKey, read, update, reconcile, remember };
})();
