const boardDrawer = document.querySelector('#board-drawer');
const boardBadge = document.querySelector('#board-count');
const boardStatus = document.querySelector('#board-status');
const boardLimit = 100;
let boardConfig;
let boardLoadError = false;
let boardMonth;
let cartScope = 'all';
const boardDates = new Map();
const boardChoices = new Map();

const boardText = content => content?.[language] || '';
const boardMoney = cents => usd.format(cents / 100);
const boardEscape = text => String(text).replace(/[&<>"']/g, value =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[value]));
function boardProduct(sku) {
  if (!sku.includes('~')) return boardConfig?.products.find(item => item.id === sku);
  const [slug, id] = sku.split('~');
  const campaign = shoppingCampaigns().find(item => item.id === slug);
  const product = campaign?.products.find(item => item.id === id);
  return product ? seasonalProduct(campaign, product) : undefined;
}
const boardVariant = (product, size) => product?.variants.find(item => item.id === size);
const boardAvailable = (product, variant) => Boolean(product?.available && variant?.available);
const boardLink = (route, label, style = 'outline') =>
  '<a class="button ' + style + '" href="' + localizedPath(route) + '">' + label + '</a>';
const boardBrowse = () => boardLink('signature-boards', 'Շարունակել գնումները');

function boardPhoto(photo, alt = '') {
  if (!photo) return '<div class="board-photo-empty">Լուսանկարը նախապատրաստվում է</div>';
  const referenceAlt = alt && ({
    'fish-reference.jpg': 'Ձկով նախուտեստների օրինակ',
    'sushi-reference.jpg': 'Սուշիի ռոլերի օրինակ'
  })[photo];
  return '<img src="/' + boardEscape(photo) + '" alt="' +
    boardEscape(referenceAlt || alt) + '" loading="lazy">' +
    (referenceAlt ? '<small>Լուսանկարը ցուցադրական է։</small>' : '');
}

function boardTotals(items) {
  let subtotal = 0;
  let available = Boolean(boardConfig) && items.length > 0;
  for (const item of items) {
    const product = boardProduct(item.sku);
    const variant = boardVariant(product, item.variant);
    subtotal += (variant?.price || 0) * item.quantity;
    available &&= boardAvailable(product, variant);
  }
  const fee = boardConfig?.delivery_fee || 0;
  const tax = Math.floor(((subtotal + fee) * (boardConfig?.tax_bps || 0) + 5000) / 10000);
  return { subtotal, fee, tax, total: subtotal + fee + tax, available };
}

function boardAmountRows(totals) {
  return '<dt>Ենթագումար</dt><dd>' + boardMoney(totals.subtotal) +
    '</dd><dt>Առաքման վճար</dt><dd>' + boardMoney(totals.fee) +
    '</dd><dt>Հարկ</dt><dd>' + boardMoney(totals.tax) + '</dd>';
}

function boardQuantity(quantity, limit = boardLimit) {
  return '<div class="board-quantity" role="group" aria-label="Քանակ">' +
    '<button type="button" data-board-step="-1" aria-label="Նվազեցնել քանակը" aria-disabled="' + (quantity <= 1) + '">−</button>' +
    '<output aria-live="polite">' + quantity + '</output>' +
    '<button type="button" data-board-step="1" aria-label="Ավելացնել քանակը" aria-disabled="' + (quantity >= limit) + '">+</button></div>';
}

function boardOptions(product, selected) {
  return product.variants.map(variant => '<option value="' + variant.id + '"' +
    (variant.id === selected ? ' selected' : '') + (!variant.available ? ' disabled' : '') + '>' +
    boardEscape(boardText(variant.name)) + ' · ' + boardMoney(variant.price) + '</option>').join('');
}

function boardSelection(product) {
  const saved = boardChoices.get(product.id);
  if (saved && boardVariant(product, saved.variant)?.available) return saved;
  return { variant: product.variants.find(variant => variant.available)?.id, quantity: saved?.quantity || 1 };
}

function boardChoiceForm(product, detail) {
  const choice = boardSelection(product);
  const variant = boardVariant(product, choice.variant);
  if (!boardAvailable(product, variant)) return '<p>Ներկայում հասանելի չէ։</p>';
  return '<form class="board-choice" data-board-product="' + product.id + '">' +
    '<label>Չափ<select name="variant">' + boardOptions(product, choice.variant) + '</select></label>' +
    (detail ? '<div class="board-choice-summary" aria-live="polite">' + boardChoiceSummary(variant, choice.quantity) + '</div>' +
      boardQuantity(choice.quantity, product.limit) : '') +
    '<button type="submit" class="button primary">Ավելացնել զամբյուղ</button></form>';
}

function boardChoiceSummary(variant, quantity) {
  return (variant.serves ? '<p>Մոտավոր չափաբաժին՝ ' + variant.serves + '</p>' : '') +
    '<p class="price">Ընդհանուր՝ <strong>' + boardMoney(variant.price * quantity) + '</strong></p>';
}

function boardLoading() {
  return boardLoadError ? '<p role="alert">Չհաջողվեց բեռնել կատալոգը։</p><button class="button outline" data-board-retry>Կրկին փորձել</button>' :
    '<p role="status">Բեռնվում է…</p>';
}

function boardsPage() {
  const cards = boardConfig?.products.map(product => {
    const name = boardEscape(boardText(product.name));
    const options = product.variants.filter(variant => boardAvailable(product, variant));
    const category = boardConfig.categories.find(item => item.id === product.category);
    const categoryName = boardText(category?.name);
    return '<article class="card board-card"><a href="' + localizedPath('signature-boards/' + product.id) + '">' +
      boardPhoto(product.photos[0], boardText(product.name)) + '</a><div>' +
      (categoryName !== boardText(product.name) ? '<p class="eyebrow">' + boardEscape(categoryName) + '</p>' : '') +
      '<h3>' + name + '</h3><p>' + boardEscape(boardText(product.summary)) + '</p>' +
      (options.length ? '<p class="price">Սկսած ' + boardMoney(Math.min(...options.map(option => option.price))) + '</p>' : '') +
      boardChoiceForm(product, false) +
      '<a class="text-link" href="' + localizedPath('signature-boards/' + product.id) + '">Դիտել ապրանքը</a></div></article>';
  });
  return shell('LOS ANGELES', 'Առանձին տախտակներ', 'Ընտրեք տախտակը, չափն ու քանակը։',
    boardConfig ? notice + (cards.length ? grid(cards, 'board-grid') : '<p>Ներկայում հասանելի չէ։</p>') : boardLoading(), ['catering', 'Քեթրինգ']);
}

function boardDetail(sku) {
  if (!boardConfig) return simplePage('Առանձին տախտակներ', '', boardLoading());
  const product = boardProduct(sku);
  if (!product) return simplePage('Առանձին տախտակներ', 'Ներկայում հասանելի չէ։', boardBrowse());
  const name = boardText(product.name);
  const extraCopy = [['Բաղադրիչներ', 'ingredients'], ['Ալերգեններ', 'allergens']].map(([label, field]) =>
    boardText(product[field]) ? '<p><strong>' + label + '</strong> · ' + boardEscape(boardText(product[field])) + '</p>' : '').join('');
  return '<section class="section board-detail"><a class="back-link" href="#boards">Առանձին տախտակներ</a>' +
    '<div class="board-detail-grid"><div class="board-photos">' + boardPhoto(product.photos[0], name) +
    (product.photos.length > 1 ? '<div class="board-photo-gallery">' +
      product.photos.slice(1).map(photo => boardPhoto(photo, name)).join('') + '</div>' : '') +
    '</div><div><h1>' + boardEscape(name) + '</h1><p>' + boardEscape(boardText(product.description)) + '</p>' +
    extraCopy + notice + boardChoiceForm(product, true) + '</div></div></section>';
}

function boardCartItems(items, editableSizes) {
  return '<ul class="board-lines">' + items.map(item => {
    const product = boardProduct(item.sku);
    const variant = boardVariant(product, item.variant);
    const name = boardText(product?.name) || item.sku;
    return '<li data-board-line="' + boardEscape(item.id) + '">' + boardPhoto(product?.photos[0]) +
      '<div class="board-line-copy"><strong>' + boardEscape(name) + '</strong>' +
      (product?.campaign ? '<p>' + campaignText(shoppingCampaigns().find(campaign => campaign.id === product.campaign)?.title) + '</p>' : '') +
      (editableSizes && product ? '<label>Չափ<select data-board-size>' +
        (!variant ? '<option selected disabled value="">Ներկայում հասանելի չէ։</option>' : '') +
        boardOptions(product, item.variant) + '</select></label>' :
        '<p>' + boardEscape(boardText(variant?.name) || item.variant) + '</p>') +
      (boardAvailable(product, variant) ? '<p>' + boardMoney(variant.price) + ' · Միավորի գին</p>' :
        '<p>Ներկայում հասանելի չէ։</p>') +
      boardQuantity(item.quantity, product?.limit) + '<button type="button" class="board-remove" data-board-remove>Հեռացնել</button></div>' +
      '<strong>' + (variant ? boardMoney(variant.price * item.quantity) : '—') + '</strong></li>';
  }).join('') + '</ul>';
}

function boardCount(items = BoardCart.read().items) {
  return items.reduce((count, item) => count + item.quantity, 0);
}

function updateBoardBadge() {
  const count = boardCount();
  boardBadge.textContent = count;
}

function renderBoardDrawer() {
  const { items } = BoardCart.read();
  const content = boardDrawer.querySelector('.board-drawer-content');
  content.innerHTML = !items.length ? '<p class="board-empty">Զամբյուղը դատարկ է։</p>' + boardBrowse() :
    (boardConfig ? boardCartItems(items, false) : boardLoading()) +
    '<div class="board-drawer-summary"><dl class="amounts"><dt>Ապրանքների քանակ</dt><dd>' + boardCount(items) +
    '</dd><dt>Ենթագումար</dt><dd>' + (boardConfig ? boardMoney(boardTotals(items).subtotal) : '—') + '</dd></dl>' +
    '<div class="actions"><button type="button" class="button outline" data-board-close>Շարունակել գնումները</button>' +
    boardLink('cart', 'Դիտել զամբյուղը') + boardLink('checkout', 'Անցնել վճարման', 'primary') + '</div></div>';
  localize(boardDrawer);
}

function orderGroups(items) {
  return [...new Set(items.map(item => item.sku.includes('~') ? item.sku.split('~')[0] : 'boards'))];
}

function selectedOrder(items = BoardCart.read().items) {
  if (cartScope === 'all' || !orderGroups(items).includes(cartScope)) return items;
  return items.filter(item => item.sku.startsWith(cartScope + '~') || cartScope === 'boards' && !item.sku.includes('~'));
}

function dateParameters(items = selectedOrder()) {
  const groups = orderGroups(items);
  const params = new URLSearchParams();
  params.set('with_boards', groups.includes('boards') ? '1' : '0');
  groups.filter(group => group !== 'boards').sort().forEach(group => params.append('campaign', group));
  return params.toString();
}

const boardDateCacheKey = month => month + ':' + language + ':' + dateParameters();

function orderScopeControl(items) {
  const groups = orderGroups(items);
  if (groups.length < 2) return '';
  return '<label>Պատվերի ապրանքներ<select data-board-scope><option value="all">Զամբյուղի բոլոր ապրանքները</option>' +
    groups.map(group => '<option value="' + boardEscape(group) + '"' + (cartScope === group ? ' selected' : '') + '>' +
      (group === 'boards' ? 'Առանձին տախտակներ' : campaignText(shoppingCampaigns().find(item => item.id === group)?.title) || boardEscape(group)) +
      '</option>').join('') + '</select></label>' +
    '<p>Եթե առաքման օրերը չեն համընկնում, ընտրեք մեկ հավաքածու և պատվիրեք առանձին։ Մնացած ապրանքները կպահպանվեն զամբյուղում։</p>';
}

function boardDatePicker(date) {
  boardMonth ||= new Date((date || dateKey(initialMonth)) + 'T12:00:00');
  const monthKey = dateKey(boardMonth).slice(0, 7);
  const monthCache = boardDateCacheKey(monthKey);
  const data = boardDates.get(monthCache);
  const days = Object.entries(data || {}).map(([day, available]) =>
    '<option value="' + day + '"' + (available ? '' : ' disabled') + (day === date ? ' selected' : '') + '>' +
    new Date(day + 'T12:00:00').toLocaleDateString(locales[language], { dateStyle: 'full' }) +
    (available ? '' : ' · ' + dateStatusLabel(boardDateStatuses.get(monthCache)?.[day])) + '</option>').join('');
  return '<div class="board-date"><h2>Առաքման ամսաթիվ</h2><div class="calendar-top">' +
    '<button type="button" data-board-month="-1" aria-label="Նախորդ ամիս"' +
    (monthKey <= dateKey(initialMonth).slice(0, 7) ? ' disabled' : '') + '>‹</button><strong>' +
    boardMonth.toLocaleDateString(locales[language], { month: 'long', year: 'numeric' }) +
    '</strong><button type="button" data-board-month="1" aria-label="Հաջորդ ամիս">›</button></div>' +
    '<label>Ամսաթիվ<select data-board-date><option value="">Ընտրեք հասանելի ամսաթիվ։</option>' + days + '</select></label>' +
    (date ? '<p>Ընտրված ամսաթիվ · ' + boardEscape(date) + '</p>' +
      (boardDates.get(boardDateCacheKey(date.slice(0, 7)))?.[date] === false ? '<p class="form-error" role="alert">' + unavailableDate + ' ' +
        boardEscape(boardDateMessages.get(boardDateCacheKey(date.slice(0, 7)))?.[date] || '') + '</p>' : '') : '') +
    (data === null ? '<p role="alert">Հասանելի օրերը չբեռնվեցին։</p><button type="button" data-board-refresh>Կրկին փորձել</button>' :
      data === undefined ? '<p role="status">Բեռնվում է…</p>' : !Object.values(data).some(Boolean) ? '<p>Այս ամսում հասանելի օրեր չկան։</p>' : '') + '</div>';
}

function boardCartPage() {
  const cart = BoardCart.read();
  const title = activeRoute === 'checkout' ? 'Ամփոփում և վճարում' : 'Զամբյուղ';
  const pending = cart.pending.find(order => !blockedPending.has(order.reference));
  const receipt = pending ? '<button class="button outline" data-board-resume="' + pending.reference + '">Շարունակել կանխավճարը</button>' : '';
  const legacy = savedDraft();
  const draft = legacy ? '<aside class="notice"><p>Պահպանված ամրագրման սևագիր</p><div class="actions">' +
    '<button class="button outline" data-draft="resume">Շարունակել</button>' +
    '<button class="button outline" data-draft="remove">Հեռացնել</button></div></aside>' : '';
  if (!cart.items.length) return simplePage(title, 'Զամբյուղը դատարկ է։', '<div class="actions">' + boardBrowse() + receipt + '</div>' + draft);
  if (!boardConfig) return simplePage(title, '', boardLoading() + draft);
  const totals = boardTotals(selectedOrder(cart.items));
  const dateConfirmed = cart.date && boardDates.get(boardDateCacheKey(cart.date.slice(0, 7)))?.[cart.date];
  return simplePage(title, '', '<div class="board-cart-layout"><div>' + boardCartItems(cart.items, true) +
    boardBrowse() + draft + '</div><aside>' + orderScopeControl(cart.items) + boardDatePicker(cart.date) +
    '<dl class="amounts">' + boardAmountRows(totals) + '<dt>Ընդհանուր գումար</dt><dd>' +
    boardMoney(totals.total) + '</dd></dl>' +
    receipt +
      '<button type="button" class="button primary" data-board-checkout' + (!totals.available || !dateConfirmed ? ' disabled' : '') +
      '>Անցնել վճարման</button></aside></div>');
}

function refreshBoardViews() {
  updateBoardBadge();
  if (['cart', 'checkout'].includes(activeRoute)) {
    route();
    refreshCartDates();
  }
  if (boardDrawer.open) renderBoardDrawer();
}

const boardDateMessages = new Map();
const boardDateStatuses = new Map();
async function loadBoardDates(monthKey) {
  const cacheKey = boardDateCacheKey(monthKey);
  const parameters = dateParameters();
  const locale = language;
  let data, messages, statuses;
  try {
    const result = await fetchAvailability('boards', monthKey, parameters);
    data = result.days;
    messages = result.messages;
    statuses = result.statuses;
  } catch {
    data = null;
  }
  if (language !== locale || cacheKey !== boardDateCacheKey(monthKey)) return data;
  const changed = JSON.stringify(data) !== JSON.stringify(boardDates.get(cacheKey)) ||
    JSON.stringify(messages) !== JSON.stringify(boardDateMessages.get(cacheKey)) ||
    JSON.stringify(statuses) !== JSON.stringify(boardDateStatuses.get(cacheKey));
  boardDates.set(cacheKey, data);
  boardDateMessages.set(cacheKey, messages);
  boardDateStatuses.set(cacheKey, statuses);
  if (changed && ['cart', 'checkout'].includes(activeRoute) && !dialog.open) {
    const focused = ['boardMonth', 'boardDate', 'boardScope', 'boardCheckout'].find(key => key in document.activeElement.dataset);
    const arrow = document.activeElement.dataset.boardMonth;
    route();
    if (focused) {
      const attribute = focused.replace(/[A-Z]/g, char => '-' + char.toLowerCase());
      page.querySelector('[data-' + attribute + (arrow ? '="' + arrow + '"' : '') + ']:not(:disabled)')?.focus();
    }
  }
  return data;
}

function refreshCartDates() {
  if (!['cart', 'checkout'].includes(activeRoute) || !boardMonth || !BoardCart.read().items.length) return;
  const month = dateKey(boardMonth).slice(0, 7);
  const selected = BoardCart.read().date.slice(0, 7);
  for (const key of new Set([month, selected])) if (key) loadBoardDates(key);
  reconcileBoardCart();
}

let catalogRequest;
function loadBoardCatalog() {
  catalogRequest ||= fetch('/api/boards').then(async response => {
    if (!response.ok) throw new Error();
    boardConfig = await response.json();
    boardLoadError = false;
  }).catch(() => {
    boardLoadError = true;
  }).finally(() => {
    catalogRequest = null;
    if (['boards', 'cart', 'checkout'].includes(activeRoute)) route();
    if (boardDrawer.open) renderBoardDrawer();
  });
  return catalogRequest;
}

async function boardCheckout() {
  const cart = BoardCart.read();
  const items = selectedOrder(cart.items);
  const totals = boardTotals(items);
  if (!totals.available || !cart.date || dialog.open) return;
  const month = cart.date.slice(0, 7), cacheKey = boardDateCacheKey(month);
  const dates = await loadBoardDates(month);
  if (dialog.open || !['cart', 'checkout'].includes(activeRoute) || cacheKey !== boardDateCacheKey(month) ||
      BoardCart.read().date !== cart.date || JSON.stringify(selectedOrder()) !== JSON.stringify(items) || !dates?.[cart.date]) return;
  state = { key: 'boards', steps: ['checkout'], index: 0, date: cart.date, guests: null, payment: 'online',
    contacts: {}, boardItems: items, boardTotals: totals };
  renderStep();
  dialog.showModal();
  refreshDepositRates();
}

function showBoardAdded() {
  boardStatus.textContent = '';
  requestAnimationFrame(() => { boardStatus.textContent = translate('Ավելացվեց զամբյուղ։'); });
}

function openBoardDrawer(added = false) {
  renderBoardDrawer();
  boardStatus.textContent = '';
  if (!boardDrawer.open) boardDrawer.showModal();
  if (!boardConfig) loadBoardCatalog();
  if (!promotions) refreshPromotions();
  if (added) showBoardAdded();
}

function addBoard(form) {
  const product = boardProduct(form.dataset.boardProduct);
  const choice = boardSelection(product);
  if (!boardAvailable(product, boardVariant(product, choice.variant))) return;
  const current = BoardCart.read().items.find(item => item.sku === product.id && item.variant === choice.variant);
  const sameProduct = BoardCart.read().items.filter(item => item.sku === product.id);
  const quantity = product.campaign ? boardCount(sameProduct) : (current?.quantity || 0);
  if (quantity + choice.quantity > (product.limit || boardLimit) || !current && BoardCart.read().items.length >= 100) {
    const error = document.createElement('p');
    error.className = 'form-error';
    error.setAttribute('role', 'alert');
    error.textContent = translate('Զամբյուղի սահմանաչափը լրացել է։');
    form.querySelector('.form-error')?.remove();
    form.append(error);
    return;
  }
  BoardCart.update(cart => {
    const item = cart.items.find(line => line.sku === product.id && line.variant === choice.variant);
    if (item) item.quantity += choice.quantity;
    else cart.items.push({ id: crypto.randomUUID(), sku: product.id, ...choice });
  });
  refreshBoardViews();
  openBoardDrawer(true);
}

function changeBoardLine(row, control) {
  let exceeded = false;
  BoardCart.update(cart => {
    const index = cart.items.findIndex(item => item.id === row.dataset.boardLine);
    if (index < 0) return;
    const item = cart.items[index];
    if (control.hasAttribute('data-board-remove')) cart.items.splice(index, 1);
    else if (control.hasAttribute('data-board-size')) {
      const match = cart.items.find(line => line.sku === item.sku && line.variant === control.value);
      if (match && match !== item) {
        if (match.quantity + item.quantity > boardLimit) { exceeded = true; return; }
        match.quantity += item.quantity;
        cart.items.splice(index, 1);
      } else if (!match) {
        item.variant = control.value;
        item.id = crypto.randomUUID();
      }
    } else {
      const previous = item.quantity;
      const product = boardProduct(item.sku);
      const other = product?.campaign ? boardCount(cart.items.filter(line => line.sku === item.sku && line.id !== item.id)) : 0;
      const limit = (product?.limit || boardLimit) - other;
      if (Number(control.dataset.boardStep) > 0 && previous >= limit) { exceeded = true; return; }
      item.quantity = Math.max(1, previous + Number(control.dataset.boardStep));
      // Later additions to a reduced line belong to the next order.
      if (item.quantity < previous && cart.pending.some(order => order.items.some(line => line.id === item.id))) {
        item.id = crypto.randomUUID();
      }
    }
  });
  const parent = boardDrawer.open ? boardDrawer : page;
  const index = Array.from(parent.querySelectorAll('[data-board-line]')).indexOf(row);
  refreshBoardViews();
  const next = parent.querySelectorAll('[data-board-line]')[index];
  const selector = control.hasAttribute('data-board-size') ? '[data-board-size]' :
    control.dataset.boardStep ? '[data-board-step="' + control.dataset.boardStep + '"]' : '[data-board-remove]';
  (next?.querySelector(selector) || parent.querySelector('button, a'))?.focus();
  if (exceeded) {
    const message = document.createElement('p');
    message.className = 'form-error';
    message.setAttribute('role', 'alert');
    message.textContent = translate('Զամբյուղի սահմանաչափը լրացել է։');
    (next || parent).append(message);
  }
}

document.addEventListener('submit', event => {
  if (!event.target.matches('[data-board-product]')) return;
  event.preventDefault();
  addBoard(event.target);
});

function updateBoardChoice(form, step = 0) {
  const product = boardProduct(form.dataset.boardProduct);
  const variant = boardVariant(product, form.elements.variant.value);
  const limit = product.limit || boardLimit;
  const quantity = Math.max(1, Math.min(limit, boardSelection(product).quantity + step));
  boardChoices.set(product.id, { variant: variant.id, quantity });
  const summary = form.querySelector('.board-choice-summary');
  if (!summary) return;
  summary.innerHTML = boardChoiceSummary(variant, quantity);
  localize(summary);
  form.querySelector('output').textContent = quantity;
  form.querySelector('[data-board-step="-1"]').setAttribute('aria-disabled', quantity === 1);
  form.querySelector('[data-board-step="1"]').setAttribute('aria-disabled', quantity >= limit);
}

document.addEventListener('change', event => {
  const control = event.target;
  if (control.matches('.board-choice select')) updateBoardChoice(control.form);
  if (control.hasAttribute('data-board-size')) changeBoardLine(control.closest('[data-board-line]'), control);
  if (control.hasAttribute('data-board-scope')) {
    cartScope = control.value;
    const [first] = selectedOrder().filter(item => item.sku.includes('~'));
    const collection = first && shoppingCampaigns().find(item => item.id === first.sku.split('~')[0]);
    const date = collection?.fulfillment.find(value => value > promotions.today);
    if (date) boardMonth = new Date(date.slice(0, 7) + '-01T12:00:00');
    route();
    page.querySelector('[data-board-scope]')?.focus();
  }
  if (control.hasAttribute('data-board-date')) {
    BoardCart.update(cart => { cart.date = control.value; });
    if (control.value) loadBoardDates(control.value.slice(0, 7));
    route();
    page.querySelector('[data-board-date]')?.focus();
  }
});

document.addEventListener('click', event => {
  const control = event.target.closest('button, #board-bag');
  if (!control) return;
  if (control.id === 'board-bag') {
    event.preventDefault();
    openBoardDrawer();
  } else if (control.hasAttribute('data-board-close')) boardDrawer.close();
  else if (control.hasAttribute('data-board-checkout')) boardCheckout();
  else if (control.hasAttribute('data-board-resume')) {
    checkoutControl('recover_order', control.dataset.boardResume).then(openBookingResult).catch(reconcileBoardCart);
  }
  else if (control.hasAttribute('data-board-retry')) loadBoardCatalog();
  else if (control.hasAttribute('data-board-refresh')) loadBoardDates(dateKey(boardMonth).slice(0, 7));
  else if (control.dataset.boardMonth) {
    boardMonth = new Date(boardMonth.getFullYear(), boardMonth.getMonth() + Number(control.dataset.boardMonth), 1);
    route();
    page.querySelector('[data-board-month="' + control.dataset.boardMonth + '"]:not(:disabled)')?.focus();
    loadBoardDates(dateKey(boardMonth).slice(0, 7));
  } else if (control.dataset.boardStep && control.getAttribute('aria-disabled') !== 'true') {
    const line = control.closest('[data-board-line]');
    if (line) changeBoardLine(line, control);
    else updateBoardChoice(control.form, Number(control.dataset.boardStep));
  } else if (control.hasAttribute('data-board-remove')) changeBoardLine(control.closest('[data-board-line]'), control);
});

const blockedPending = new Set();
async function reconcileBoardCart() {
  const pending = BoardCart.read().pending;
  if (!pending.length) return;
  const results = await Promise.allSettled(pending.map(order => BoardCart.reconcile(order.reference)));
  let changed = BoardCart.read().pending.length !== pending.length;
  results.forEach((result, index) => {
    if (result.status !== 'fulfilled' || !result.value) return;
    const reference = pending[index].reference;
    const unavailable = result.value === 'unavailable';
    if (unavailable !== blockedPending.has(reference)) changed = true;
    if (unavailable) blockedPending.add(reference);
    else blockedPending.delete(reference);
  });
  if (changed && !dialog.open) {
    updateBoardBadge();
    if (['cart', 'checkout'].includes(activeRoute)) route();
    if (boardDrawer.open) renderBoardDrawer();
  }
}

function initializeBoardStore() {
  updateBoardBadge();
  window.addEventListener('storage', event => {
    if (event.key === BoardCart.storageKey) refreshBoardViews();
  });
  reconcileBoardCart();
  window.addEventListener('pageshow', event => {
    if (event.persisted) { refreshBoardViews(); reconcileBoardCart(); }
  });
}

function cateringPage() {
  const services = [
    ['build', 'Անհատական մենյու', 'table.jpg', 'Ընտրեք օրը, հյուրերի քանակը և ուտեստները։', 'Բացահայտել մենյուն'],
    ['boards', 'Առանձին տախտակներ', 'boards-editorial.jpg', 'Պանրի, մրգերի, ապխտած ձկան և սուշիի տախտակներ։', 'Դիտել կատալոգը'],
    ['seasonal', 'Սեզոնային առաջարկներ', 'gallery-display.jpg', 'Տոնական ուտեստներ ընտանեկան և ընկերական հավաքույթների համար։', 'Դիտել տոնական մենյուն'],
    ['weddings', 'Հարսանեկան քեթրինգ', '', 'Երեք փաթեթ՝ հարսի տանը ընդունելություն կազմակերպելու համար։', 'Համեմատել փաթեթները']
  ];
  return shell('LOS ANGELES', 'Քեթրինգ', 'Քեյթրինգ Լոս Անջելեսում՝ ընտանեկան հավաքույթներից մինչև հարսանիքներ։',
    grid(services.map(([route, name, photo, detail, label]) =>
      card(name, '<p>' + detail + '</p>' + boardLink(paths[route], label), photo, '')), 'catering-overview'));
}

const cateringMenu = document.querySelector('.catering-nav');
const cateringButton = cateringMenu.querySelector('.catering-toggle');
const cateringPanel = cateringMenu.querySelector('#catering-subnav');
const cateringDesktop = matchMedia('(min-width: 901px)');
let cateringPinned = false;

function setCateringMenu(open) {
  if (!open) cateringPinned = false;
  cateringButton.setAttribute('aria-expanded', String(open));
  cateringPanel.inert = !open;
}
cateringButton.addEventListener('click', () => {
  cateringPinned = !cateringPinned;
  setCateringMenu(cateringPinned);
});
cateringMenu.addEventListener('pointerenter', event => {
  if (cateringDesktop.matches && event.pointerType === 'mouse') setCateringMenu(true);
});
cateringMenu.addEventListener('pointerleave', event => {
  if (cateringDesktop.matches && event.pointerType === 'mouse' && !cateringPinned &&
    !cateringPanel.contains(document.activeElement)) setCateringMenu(false);
});
cateringMenu.addEventListener('focusout', event => {
  if (!cateringMenu.contains(event.relatedTarget)) setCateringMenu(false);
});
cateringMenu.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !cateringPanel.inert) {
    cateringButton.focus();
    setCateringMenu(false);
  }
});
document.addEventListener('pointerdown', event => {
  if (!cateringMenu.contains(event.target)) setCateringMenu(false);
});
