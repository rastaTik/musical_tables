const page = document.querySelector('#page');
const dialog = document.querySelector('#booking');
const title = document.querySelector('#flow-title');
const progress = document.querySelector('#progress');
const form = document.querySelector('#flow');
const fields = document.querySelector('#fields');
const next = document.querySelector('#next');
const back = document.querySelector('#back');
const languageSelect = document.querySelector('#site-language');
const announcementBar = document.querySelector('#homepage-announcement');
const locales = { en: 'en-US', hy: 'hy-AM', ru: 'ru-RU' };
const translationPattern = new RegExp(Object.keys(translations)
  .sort((a, b) => b.length - a.length)
  .map(text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  .join('|'), 'gu');
const originalCopy = new WeakMap();
let language = document.documentElement.lang;

function translate(text) {
  if (language === 'hy') return text;
  return text.replace(translationPattern, match => translations[match][language === 'en' ? 0 : 1]);
}

function localize(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!originalCopy.has(node)) originalCopy.set(node, node.nodeValue);
    node.nodeValue = translate(originalCopy.get(node));
  }
  for (const element of root.querySelectorAll('[alt], [aria-label], [lang]:not(option)')) {
    if (!originalCopy.has(element)) {
      originalCopy.set(element, [...element.attributes].filter(attribute => ['alt', 'aria-label', 'lang'].includes(attribute.name))
        .map(attribute => [attribute.name, attribute.value]));
    }
    for (const [name, value] of originalCopy.get(element)) {
      element.setAttribute(name, name === 'lang' ? (language === 'ru' ? 'ru' : value) : translate(value));
    }
  }
}

const metaDescription = document.querySelector('meta[name="description"]');
const originalDescription = metaDescription.content;
const originalTitle = document.title;

function applyLanguage() {
  document.documentElement.lang = language;
  languageSelect.value = language;
  for (const button of document.querySelectorAll('[data-language]')) {
    button.setAttribute('aria-pressed', String(button.dataset.language === language));
  }
  document.title = translate(originalTitle);
  usd = currency();
  metaDescription.content = translate(originalDescription);
  for (const region of document.querySelectorAll('.skip, .site-header, .site-footer')) localize(region);
  updateBoardBadge();
  for (const control of [document.querySelector('#close'), back]) {
    if (!originalCopy.has(control)) originalCopy.set(control, control.getAttribute('aria-label') ?? control.textContent);
    const label = translate(originalCopy.get(control));
    if (control.hasAttribute('aria-label')) control.setAttribute('aria-label', label);
    else control.textContent = label;
  }
}

const currency = () => new Intl.NumberFormat(locales[language], { style: 'currency', currency: 'USD' });
let usd = currency();
const prices = (small, medium, large) => [
  { size: 'Փոքր', price: small, serves: 4 },
  { size: 'Միջին', price: medium, serves: 8 },
  { size: 'Մեծ', price: large, serves: 12 }
];
const boards = [
  { id: 'cheese', name: 'Պանրի տախտակ', image: 'cheese.jpg', detail: 'Պանրի տեսականի՝ մրգերով և ընկույզով։', sizes: prices(65, 95, 135) },
  { id: 'fruit', image: 'fruit.jpg', name: 'Մրգերի տախտակ', detail: 'Սեզոնային թարմ մրգերի տեսականի։', sizes: prices(45, 70, 100) },
  { id: 'fish', image: 'placeholder.png', name: 'Ապխտած ձկան տախտակ', detail: 'Ապխտած ձկան տեսականի՝ թթու վարունգով ու կանաչիով։', sizes: prices(85, 120, 160) },
  { id: 'sushi', image: 'placeholder.png', name: 'Սուշիի տախտակ', detail: 'Սուշիի տեսականի՝ տարբեր ռոլերով։', sizes: prices(80, 115, 155) }
];
const custom = [
  boards[0], boards[1],
  { id: 'salad', name: 'Սեզոնային աղցան', image: 'placeholder.png', detail: 'Սեզոնային կանաչիներով և բանջարեղենով։', sizes: prices(30, 45, 63) },
  { id: 'sides', name: 'Տաք ուտեստների տեսականի', image: 'table.jpg', detail: 'Մատուցման համար պատրաստ տաք ուտեստներ։', sizes: prices(70, 98, 130) }
];
const seasonal = [
  { id: 'turkey', name: 'Ամբողջական տապակած հնդկահավ', image: 'placeholder.png', detail: 'Տոնական սեղանի հիմնական ուտեստ՝ 8–10 հյուրի համար։', sizes: [{ size: '8–10 անձ', price: 165 }] },
  { id: 'side', name: 'Տոնական խավարտ', image: 'placeholder.png', detail: 'Սեզոնային բանջարեղեն և կանաչիներ։', sizes: prices(34, 54, 75) }
];
const packages = [
  { id: 'basic', name: 'Basic', price: 420, image: 'placeholder.png', items: ['Ողջույնի սեղան', 'Սառը նախուտեստներ'] },
  { id: 'standard', name: 'Standard', price: 680, image: 'placeholder.png', items: ['Ողջույնի սեղան', 'Սառը և տաք ուտեստներ', 'Սեղանի ձևավորում'] },
  { id: 'premium', name: 'Premium', price: 980, image: 'placeholder.png', items: ['Ընդլայնված մենյու', 'Սեղանի ամբողջական ձևավորում', 'Մատուցման թիմ'] }
];
const cities = {
  'los-angeles': { name: 'Լոս Անջելես', group: 'Սեզոնային սեղան', time: 'Դեկտեմբերի 12 · 11:00', duration: '2 ժամ', price: '$95', spaces: 6 },
  yerevan: { name: 'Երևան', group: 'Հայկական տոնական մենյու', time: 'Դեկտեմբերի 19 · 15:00', duration: '2 ժամ', price: '18,000 ֏', spaces: 8 }
};
const flowNames = {
  custom:'Անհատական մենյու', boards:'Signature Boards', seasonal:'Thanksgiving', weddings:'Հարսանեկան քեյթրինգ'
};
const menus = { custom, boards, seasonal };
const notice = '<p class="notice">Նախատիպ · Ուտեստները, գներն ու հասանելիությունը օրինակային են։</p>';
const action = (label, flow, item = '') =>
  '<button class="button primary" data-flow="' + flow + '"' + (item ? ' data-item="' + item + '"' : '') + '>' + label + '</button>';
const img = (src, alt) => src === 'placeholder.png'
  ? '<div class="service-panel placeholder">Լուսանկարը նախապատրաստվում է</div>' : src ? '<img src="/' + src + '" srcset="/' + src.replace('.jpg', '-small.jpg') + ' 1x, /' + src + ' 2x" alt="' + alt + '" loading="lazy">' : '';
const card = (heading, body, image = '', alt = '') =>
  '<article class="card">' + img(image, alt) + '<div><h3>' + heading + '</h3>' + body + '</div></article>';
const shell = (label, heading, detail, body, parent) =>
  '<section class="page-title">' + (parent ? '<a class="back-link" href="#' + parent[0] + '">' + parent[1] + '</a>' : '') +
  '<p class="eyebrow">' + label + '</p><h1>' + heading + '</h1><p>' + detail +
  '</p></section><section class="section">' + body + '</section>';
const grid = (cards, className = '') => '<div class="card-grid ' + className + '">' + cards.join('') + '</div>';

function catalog(flow) {
  return grid(menus[flow].map(item => card(item.name,
    '<p>' + item.detail + '</p><p class="price">Սկսած ' + usd.format(item.sizes[0].price) + '</p>' +
    action('Ընտրել չափը', flow, item.id), item.image, item.name)));
}

function cityPage(key) {
  const city = cities[key];
  const body = '<p>Խմբային գործնական դաս՝ համտեսով։</p><p>' + city.time + ' · ' + city.duration +
    '</p><p class="price">' + city.price + ' · ' + city.spaces + ' ազատ տեղ</p>' + action('Լրացնել հայտը', key);
  return shell('CULINARY CLASSES', city.name, 'Ընտրեք խումբը և թողեք ձեր կոնտակտային տվյալները։ Մասնակցությունը հաստատվում է հեռախոսով։',
    notice + '<div class="single-card">' + card(city.group, body, 'placeholder.png', 'Խոհանոց') + '</div>', ['classes', 'Բոլոր քաղաքները']);
}

const paths = { home:'', catering:'catering', build:'catering/build-your-menu', boards:'signature-boards',
  seasonal:'seasonal', weddings:'weddings', classes:'classes', 'los-angeles':'classes/los-angeles',
  yerevan:'classes/yerevan', shop:'shop', gallery:'gallery', about:'about', contact:'contact', faq:'faq',
  cart:'cart', checkout:'checkout', privacy:'privacy', terms:'terms', 'cancellation-policy':'cancellation-policy' };
const localizedPath = (path = '', locale = language) => '/' + locale + '/' + path;
const gallery = [
  ['gallery-grazing.jpg', 'Մրգերով ու պանրով ձևավորված սեղան'],
  ['gallery-display.jpg', 'Ընդհանուր սեղանին մատուցված ուտեստներ'],
  ['gallery-outdoors.jpg', 'Բացօթյա սեղան՝ մատուցման պատրաստ ուտեստներով']
];

function simplePage(title, copy, extra = '') {
  return shell('Musical Tables', title, copy, extra);
}

function savedDraft() {
  try { return JSON.parse(sessionStorage.getItem('mt-reservation')); }
  catch { return null; }
}

function saveDraft() {
  if (!state || state.city || state.boardItems) return;
  const { contacts, attempt, ...draft } = state;
  try { sessionStorage.setItem('mt-reservation', JSON.stringify(draft)); }
  catch { /* Keep the current dialog usable when browser storage is unavailable. */ }
}

const routes = {
  catering: cateringPage,
  build: () => '<section class="split catering-feature"><img src="/hero.jpg" srcset="/hero-small.jpg 1x, /hero.jpg 2x" alt="Հավաքույթի համար բացված սեղան"><div><p class="eyebrow">CUSTOM CATERING / LOS ANGELES</p><h1>Անհատական մենյու</h1><p>Ընտրեք միջոցառման օրը և հյուրերի քանակը։ Դրանց հիման վրա կտեսնեք առաջարկվող չափաբաժիններն ու նախնական գինը։</p>' + action('Ընտրել ամսաթիվը', 'custom') + '</div></section>' +
    '<section class="section"><div class="section-intro"><h2>Մենյուի օրինակներ</h2></div>' + catalog('custom') + '</section>',
  boards: boardsPage,
  seasonal: seasonalOffers,
  weddings: () => '<section class="split catering-feature"><img src="/gallery-outdoors.jpg" srcset="/gallery-outdoors-small.jpg 1x, /gallery-outdoors.jpg 2x" alt=""><div><p class="eyebrow">WEDDING CATERING / LOS ANGELES</p><h1>Հարսանեկան քեյթրինգ</h1><p>Հարսի տանը ընդունելության երեք փաթեթ։ Բոլոր փաթեթներին կարելի է ավելացնել սև խավիար՝ ' + usd.format(500) + '։</p>' + action('Ընտրել ամսաթիվը', 'weddings') + '</div></section>' +
    '<section class="section"><div class="section-intro"><h2>Համեմատել փաթեթները</h2></div>' + notice + grid(packages.map(pkg =>
      card(pkg.name, '<ul class="details">' + pkg.items.map(item => '<li>' + item + '</li>').join('') + '</ul><p class="price">' +
        usd.format(pkg.price) + '</p>' + action('Ընտրել այս փաթեթը', 'weddings', pkg.id), pkg.image, pkg.name))) + '</section>',
  classes: () => shell('CULINARY CLASSES', 'Խմբային դասընթացներ', 'Ընտրեք քաղաքը և դիտեք դրա դասացուցակը։',
    grid(Object.entries(cities).map(([key, city]) => card(city.name, '<p>' + city.group + '</p><a class="button outline" href="#' + key + '">Դիտել դասացուցակը</a>', 'placeholder.png', 'Խոհանոց')), 'city-grid')),
  'los-angeles': () => cityPage('los-angeles'),
  yerevan: () => cityPage('yerevan'),
  shop: shopPage,
  gallery: () => simplePage('Պատկերասրահ', '', '<div class="card-grid gallery">' + gallery.map(([file, alt]) =>
    '<a href="/' + file + '" target="_blank" rel="noopener">' + img(file, alt) + '</a>').join('') + '</div>'),
  about: () => simplePage('Մեր մասին', 'Անհատական մենյուներ և ձևավորված սեղաններ՝ մտերիմ հավաքույթների ու մեծ տոնակատարությունների համար։'),
  contact: () => simplePage('Կապ', 'ՔԵՅԹՐԻՆԳ · ԼՈՍ ԱՆՋԵԼԵՍ', action('Ընտրել ամսաթիվը', 'custom')),
  faq: () => simplePage('Հարցեր', 'Ընտրեք օրը, հյուրերի քանակը և ուտեստները։',
    '<dl><dt>Միջոցառման հասցե կամ ZIP կոդ</dt><dd>ՔԵՅԹՐԻՆԳ · ԼՈՍ ԱՆՋԵԼԵՍ</dd><dt>Վճարման եղանակ</dt><dd>Առցանց · 10% կանխավճար<br>Կանխիկ՝ առաքման պահին · 30% առցանց կանխավճար</dd></dl>'),
  cart: boardCartPage,
  checkout: boardCartPage,
  privacy: () => simplePage('Գաղտնիություն', 'Հաստատված նյութը դեռ հասանելի չէ։'),
  terms: () => simplePage('Պայմաններ', 'Հաստատված նյութը դեռ հասանելի չէ։'),
  'cancellation-policy': () => simplePage('Չեղարկում', 'Հաստատված նյութը դեռ հասանելի չէ։'),
  'order-success': () => simplePage('Ամփոփում և վճարում', 'Բացեք պատվերի անհատական հղումը։')
};

let activeRoute = '';

function renderPage(key) {
  page.replaceChildren();
  if (Object.hasOwn(routes, key)) page.innerHTML = routes[key]();
  else page.append(document.querySelector('#home').content.cloneNode(true));
  localize(page);
}

function route() {
  slider?.();
  slider = undefined;
  const path = promotions?.preview_home ? '' : promotions?.preview ? 'seasonal/' + promotions.preview :
    location.pathname === '/admin/homepage/preview' ? '' : location.pathname.split('/').slice(2).join('/').replace(/\/$/, '');
  if (path.startsWith('signature-boards/')) {
    activeRoute = 'boards';
    page.innerHTML = boardDetail(path.split('/')[1]);
    localize(page);
  } else if (path.startsWith('seasonal/')) {
    activeRoute = 'seasonal';
    page.innerHTML = renderCampaign(shoppingCampaigns().find(item => campaignURL(item) === path));
    localize(page);
  } else {
    activeRoute = Object.keys(paths).find(key => paths[key] === path) ||
      (path.startsWith('seasonal/') ? 'seasonal' : path.startsWith('classes/') ? path.split('/')[1] : 'order-success');
    renderPage(activeRoute);
    if (activeRoute === 'home') mountHomepage();
  }
  const active = ['los-angeles', 'yerevan'].includes(activeRoute) ? 'classes' : activeRoute;
  const announcement = promotions?.hero?.announcement;
  announcementBar.textContent = promotions?.preview_home || (active === 'home' && announcement?.enabled ?
    announcement.text[language] || announcement.text.en : '');
  announcementBar.hidden = !announcementBar.textContent;
  document.querySelector('#board-bag').hidden = active === 'shop';
  const cateringRoutes = ['build', 'boards', 'seasonal', 'weddings'];
  page.dataset.editorial = active === 'catering' || cateringRoutes.includes(active) ? 'catering' : active;
  document.querySelector('.catering-nav').classList.toggle('is-current', cateringRoutes.includes(active));
  document.querySelectorAll('.site-header nav a').forEach(link => {
    if (link.hash === '#' + active || link.pathname === localizedPath(paths[active])) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  document.title = (page.querySelector('h1')?.textContent.trim().replace(/\s+/g, ' ') || 'Musical Tables') + ' | Musical Tables';
  for (const link of document.querySelectorAll('a[href^="#"]')) {
    const key = link.hash.slice(1);
    if (Object.hasOwn(paths, key)) link.href = localizedPath(paths[key]);
  }
  if (['cart', 'checkout'].includes(activeRoute) && BoardCart.read().items.length && boardMonth) {
    const month = dateKey(boardMonth).slice(0, 7);
    const selected = BoardCart.read().date.slice(0, 7);
    for (const key of new Set([month, selected])) {
      if (key && !boardDates.has(boardDateCacheKey(key))) loadBoardDates(key);
    }
  }
}

const laDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit' });
const laParts = Object.fromEntries(laDate.formatToParts(new Date()).map(({type, value}) => [type, value]));
const today = new Date(Number(laParts.year), Number(laParts.month) - 1, Number(laParts.day), 12);
const initialMonth = new Date(today.getFullYear(), today.getMonth(), 1);
const dateKey = date => [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(v => String(v).padStart(2, '0')).join('-');
const availability = new Map();
function openDate(date) {
  const key = dateKey(date);
  if (availability.has(state.key + key)) return availability.get(state.key + key);
  return false;
}

const unavailableDate = 'Այս ամսաթիվն անհասանելի է։ Խնդրում ենք ընտրել այլ ամսաթիվ։';
const dateMessages = new Map();
const dateStatuses = new Map();
const dateStatusLabel = status => ({ full: 'Ազատ տեղ չկա', unavailable: 'Անհասանելի', available: 'Հասանելի' })[status] || '';
let bookingSubmitting = false;
const availabilityRequests = new Map();

function fetchAvailability(flow, month, parameters = '') {
  const query = 'flow=' + flow + '&month=' + month + '&details=1&locale=' + language + '&' + parameters;
  if (!availabilityRequests.has(query)) {
    availabilityRequests.set(query, fetch('/api/availability?' + query, { cache: 'no-store' })
      .then(response => {
        if (!response.ok) throw new Error();
        return response.json();
      }).finally(() => availabilityRequests.delete(query)));
  }
  return availabilityRequests.get(query);
}

function showUnavailableDate(message = '') {
  const error = fields.querySelector('.form-error');
  error.dataset.dateNotice = '1';
  error.textContent = translate(unavailableDate) + (message ? ' ' + message : '');
}

function recoverDate(message = '') {
  if (state.boardItems) {
    showUnavailableDate(message);
    const change = document.createElement('button');
    change.type = 'button';
    change.textContent = translate('Ընտրեք հասանելի ամսաթիվ։');
    change.addEventListener('click', () => {
      dialog.close();
      location.assign(localizedPath('cart'));
    });
    fields.querySelector('.form-error').append(' ', change);
    return;
  }
  const dateIndex = state.steps.indexOf('date');
  if (state.index !== dateIndex) {
    state.resumeIndex = state.index;
    state.index = dateIndex;
    state.cursor = new Date(state.date.slice(0, 7) + '-01T12:00:00');
  }
  state.date = '';
  saveDraft();
  renderStep();
  showUnavailableDate(message);
}

async function loadAvailability({ checkSelected = true } = {}) {
  if (!state || state.city || !dialog.open || bookingSubmitting) return;
  const current = state, locale = language, selected = state.date;
  const step = state.steps[state.index];
  const visibleMonth = dateKey(state.cursor || initialMonth).slice(0, 7);
  const month = step === 'date' ? visibleMonth : selected.slice(0, 7);
  if (!month) return;
  try {
    const parameters = current.boardItems ? dateParameters(current.boardItems) : '';
    const selectedMonth = selected.slice(0, 7);
    const [visible, checked] = await Promise.all([
      fetchAvailability(current.key, month, parameters),
      checkSelected && selectedMonth && selectedMonth !== month ? fetchAvailability(current.key, selectedMonth, parameters) : null
    ]);
    if (state !== current || !dialog.open || language !== locale || bookingSubmitting) return;
    const { days, messages, statuses } = visible;
    for (const result of [visible, checked].filter(Boolean)) {
      for (const [day, available] of Object.entries(result.days)) {
        availability.set(current.key + day, available);
        dateMessages.set(current.key + day, result.messages[day]);
        dateStatuses.set(current.key + day, result.statuses[day]);
      }
    }
    if (checkSelected && selected && selected === current.date && (checked || visible).days[selected] === false) {
      recoverDate((checked || visible).messages[selected]);
      return;
    }
    if (state.steps[state.index] === 'date' && dateKey(state.cursor).startsWith(month)) {
      for (const button of fields.querySelectorAll('[data-date]')) {
        const day = button.dataset.date;
        button.disabled = !days[day];
        const status = translate(dateStatusLabel(statuses[day]));
        button.dataset.availability = statuses[day];
        button.title = [status, messages[day]].filter(Boolean).join(' · ');
        button.setAttribute('aria-label', [button.dataset.dateLabel, status].filter(Boolean).join(' · '));
      }
    }
  } catch {
    if (state === current && step === 'date' && state.steps[state.index] === 'date') {
      fields.querySelector('.form-error').textContent = translate('Չհաջողվեց ուղարկել հայտը։');
    }
  }
}

function refreshBookingCalendars() {
  if (document.hidden) return;
  if (!next.disabled) loadAvailability();
  refreshCartDates();
  if (activeRoute === 'seasonal') refreshPromotions();
}
window.addEventListener('focus', refreshBookingCalendars);
window.addEventListener('pageshow', refreshBookingCalendars);
document.addEventListener('visibilitychange', refreshBookingCalendars);
setInterval(refreshBookingCalendars, 10000);
let state;


function calendar() {
  const { cursor } = state;
  const year = cursor.getFullYear(), month = cursor.getMonth();
  const first = (cursor.getDay() + 6) % 7;
  const count = new Date(year, month + 1, 0).getDate();
  const days = Array.from({ length: count }, (_, index) => {
    const day = index + 1;
    const date = new Date(year, month, day, 12);
    const key = dateKey(date);
    const dateLabel = date.toLocaleDateString(locales[language], { dateStyle: 'full' });
    const status = dateStatuses.get(state.key + key) || '';
    return '<button type="button" class="day" data-date="' + key + '" data-date-label="' + dateLabel +
      '" data-availability="' + status + '" aria-pressed="' + (key === state.date) + '" aria-label="' +
      [dateLabel, dateStatusLabel(status)].filter(Boolean).join(' · ') + '"' + (openDate(date) ? '' : ' disabled') + '>' + day + '</button>';
  }).join('');
  return '<div class="calendar-top"><button type="button" data-month="-1" aria-label="Նախորդ ամիս"' +
    (cursor <= initialMonth ? ' disabled' : '') + '>‹</button><strong>' + cursor.toLocaleDateString(locales[language], { month: 'long', year: 'numeric' }) +
    '</strong><button type="button" data-month="1" aria-label="Հաջորդ ամիս">›</button></div><div class="calendar">' +
    ['Երկ', 'Երք', 'Չրք', 'Հնգ', 'Ուրբ', 'Շբթ', 'Կիր'].map(day => '<span>' + day + '</span>').join('') +
    '<span></span>'.repeat(first) + days + '</div><p class="date-legend"><span>Հասանելի</span><span>Ազատ տեղ չկա</span><span>Անհասանելի</span></p><p class="notice">Օրինակային օրացույց · Լոս Անջելեսի ժամային գոտի</p>';
}

function defaultSize(item) {
  const index = item.sizes.findIndex(size => size.serves >= state.guests);
  return index < 0 ? item.sizes.length - 1 : index;
}

function menuFields() {
  const isCustom = state.key === 'custom';
  const items = menus[state.key].map(item => {
    const recommendedIndex = defaultSize(item);
    const choice = state.order[item.id] || { size: recommendedIndex, qty: 0 };
    const serves = item.sizes[recommendedIndex].serves;
    const sizeField = '<label>Չափ<select name="size-' +
      item.id + '" aria-label="Չափ · ' + item.name + '">' + item.sizes.map((size, index) =>
        '<option value="' + index + '"' + (index === choice.size ? ' selected' : '') + '>' +
        size.size + ' · ' + usd.format(size.price) + '</option>').join('') + '</select></label>';
    const input = '<input id="menu-qty-' + item.id + '" name="qty-' + item.id + '" aria-label="Քանակ · ' + item.name +
      '" type="number" min="0" max="100" required value="' + choice.qty + '">';
    if (!isCustom) {
      return '<div class="order-item"><div><strong>' + item.name + '</strong><small>' + item.detail +
        '</small></div>' + sizeField + '<label>Քանակ' + input + '</label></div>';
    }
    const quantityButton = (step, icon, label) => '<button type="button" data-quantity-step="' + step +
      '" aria-label="' + label + ' · ' + item.name + '">' + icon + '</button>';
    return '<article class="menu-card"><div class="menu-card-heading">' +
      (item.image === 'placeholder.png' ? '' : img(item.image, '')) +
      '<div><h4>' + item.name + '</h4><p>' + item.detail + '</p></div></div>' +
      '<p class="menu-portion">Առաջարկ՝ ' + Math.ceil(state.guests / serves) + ' · Հյուրեր՝ ըստ չափի՝ ' + serves +
      '</p><div class="menu-card-controls">' + sizeField +
      '<div><label for="menu-qty-' + item.id + '">Քանակ</label><div class="quantity-stepper">' +
      quantityButton(-1, '−', 'Նվազեցնել քանակը') +
      input +
      quantityButton(1, '+', 'Ավելացնել քանակը') + '</div></div></div></article>';
  }).join('');
  if (!isCustom) return items + '<p class="price">Ընդհանուր՝ <output id="live-total"></output></p>';
  return '<div class="menu-intro"><h3 tabindex="-1">Ընտրեք ուտեստները</h3><p>Հյուրերի քանակ՝ <strong>' +
    state.guests + '</strong></p></div><div class="menu-grid">' + items + '</div>';
}

function weddingFields() {
  return '<fieldset class="payment"><legend>Փաթեթ</legend>' + packages.map(pkg =>
    '<label><input type="radio" name="package" value="' + pkg.id + '" required' + (state.package === pkg.id ? ' checked' : '') +
    '> ' + pkg.name + ' · ' + usd.format(pkg.price) + '<small> · ' + pkg.items.join(', ') + '</small></label>').join('') +
    '</fieldset><label><input type="checkbox" name="caviar"' + (state.caviar ? ' checked' : '') + '> Սև խավիար · +$500</label><p class="price">Ընդհանուր՝ <output id="live-total"></output></p>';
}

function lines() {
  if (state.boardItems) return state.boardItems.map(item => {
    const product = boardProduct(item.sku);
    const variant = boardVariant(product, item.variant);
    return { label: boardEscape(boardText(product?.name) || item.sku) + ' · ' +
      boardEscape(boardText(variant?.name) || item.variant) + ' × ' + item.quantity,
      unit: (variant?.price || 0) / 100, price: (variant?.price || 0) * item.quantity / 100 };
  });
  if (state.key === 'weddings') {
    const pkg = packages.find(item => item.id === state.package);
    return [...(pkg ? [{ label: pkg.name, price: pkg.price }] : []), ...(state.caviar ? [{ label: 'Սև խավիար', price: 500 }] : [])];
  }
  return menus[state.key].flatMap(item => {
    const choice = state.order[item.id];
    if (!choice?.qty) return [];
    const size = item.sizes[choice.size];
    return [{ label: item.name + ' · ' + size.size + ' × ' + choice.qty, price: size.price * choice.qty }];
  });
}

function total() { return state.boardTotals ? state.boardTotals.total / 100 : lines().reduce((sum, entry) => sum + entry.price, 0); }

function contacts(isClass = false) {
  return '<div class="contact-grid"><label>Անուն<input name="name" autocomplete="name" required maxlength="120"></label>' +
    '<label>Հեռախոս<input name="phone" type="tel" autocomplete="tel" required maxlength="50"></label>' +
    '<label>Էլ․ փոստ' + (isClass ? ' (ըստ ցանկության)' : '') + '<input name="email" type="email" autocomplete="email" ' +
    (isClass ? '' : 'required ') + 'maxlength="254"></label>' +
    (isClass ? '' : '<label>Միջոցառման հասցե կամ ZIP կոդ<input name="address" autocomplete="street-address" required maxlength="200"></label>') +
    '<label>Մեկնաբանություն (ըստ ցանկության)<textarea name="notes" rows="2" maxlength="500"></textarea></label></div>';
}

let depositRates = { online: 1000, cash: 3000 };

async function refreshDepositRates() {
  try {
    const response = await fetch('/api/payment-settings', { cache: 'no-store' });
    if (!response.ok) return;
    depositRates = await response.json();
    const summary = dialog.open && fields.querySelector('#amounts');
    if (summary && !bookingSubmitting) {
      summary.innerHTML = amounts();
      localize(summary);
    }
  } catch { /* The server checks the quoted deposit when booking is submitted. */ }
}

function quotedDeposit() {
  const cents = state.boardTotals?.total ?? Math.round(total() * 100);
  const basisPoints = depositRates[state.payment] ?? depositRates.online;
  return Math.max(1, Math.floor((cents * basisPoints + 5000) / 10000));
}

function amounts() {
  const value = total();
  const rate = (depositRates[state.payment] ?? depositRates.online) / 100;
  const deposit = quotedDeposit() / 100;
  return '<dl class="amounts">' + (state.boardTotals ? boardAmountRows(state.boardTotals) : '') +
    '<dt>Նախնական ընդհանուր արժեք</dt><dd>' + usd.format(value) +
    '</dd><dt>Կանխավճար (' + rate + '%)</dt><dd>' + usd.format(deposit) + '</dd><dt>Մնացորդ</dt><dd>' +
    usd.format(value - deposit) + '</dd></dl>';
}

function checkout() {
  return '<p><strong>Ամսաթիվ</strong> · ' + state.date + (state.guests ? ' · ' + state.guests + ' հյուր' : '') +
    '</p><ul class="details">' + lines().map(entry => '<li>' + entry.label + ' · ' + (entry.unit === undefined ? '' : usd.format(entry.unit) + ' / Միավորի գին · ') +
      usd.format(entry.price) + '</li>').join('') +
    '</ul>' + contacts() + '<fieldset class="payment"><legend>Վճարման եղանակ</legend><label><input type="radio" name="payment" value="online"' +
    (state.payment === 'online' ? ' checked' : '') + '> Առցանց · 10% կանխավճար</label><label><input type="radio" name="payment" value="cash"' +
    (state.payment === 'cash' ? ' checked' : '') + '> Կանխիկ՝ առաքման պահին · 30% առցանց կանխավճար</label></fieldset>' +
    (state.boardItems ? '<p>Առցանց վճարման դեպքում մնացորդը վճարվում է պատվերի հաստատումից հետո, իսկ կանխիկի դեպքում՝ առաքման պահին։</p>' : '') +
    '<div id="amounts">' + amounts() + '</div>' +
    (state.boardItems ? '' : '<a class="text-link" href="' + localizedPath('cart') + '">Պահպանել զամբյուղում</a>') + '<label><input type="checkbox" name="accepted" required> Ընդունում եմ փորձնական պատվերի պայմանները։</label>';
}

const stepLabels = { date:'Ամսաթիվ', guests:'Հյուրերի քանակ', menu:'Մենյու', package:'Փաթեթ', checkout:'Ամփոփում և վճարում', registration:'Գրանցման հայտ' };

function renderStep() {
  const step = state.steps[state.index];
  title.textContent = translate(state.city ? 'Դասընթաց · ' + state.city.name : state.boardItems ? 'Ամփոփում և վճարում' : flowNames[state.key]);
  const customMenu = state.key === 'custom' && step === 'menu';
  dialog.classList.toggle('menu-builder', customMenu);
  const stepLabel = (state.index + 1) + ' / ' + state.steps.length + ' · ' + translate(stepLabels[step]);
  progress.textContent = stepLabel;
  if (customMenu) {
    const track = document.createElement('progress');
    track.max = state.steps.length;
    track.value = state.index + 1;
    track.setAttribute('aria-label', stepLabel);
    progress.append(track);
  }
  const summary = dialog.querySelector('.menu-summary');
  summary.hidden = !customMenu;
  localize(summary);
  fields.scrollTop = 0;
  back.hidden = state.index === 0;
  next.hidden = false;
  next.textContent = translate(['checkout', 'registration'].includes(step) ? 'Ուղարկել հայտը' : 'Շարունակել');
  const content = {
    date: calendar,
    guests: () => '<label>Հյուրերի քանակ<input name="guests" type="number" min="1" max="500" required value="' + state.guests + '"></label>',
    menu: menuFields,
    package: weddingFields,
    checkout,
    registration: () => '<p><strong>' + state.city.group + '</strong> · ' + state.city.time + '</p>' + contacts(true) +
      '<p class="notice">Փորձնական հայտ։ Իրական դասի մասնակցությունը հաստատվում է հեռախոսով։</p>'
  };
  fields.innerHTML = content[step]() + '<p class="form-error" role="alert"></p>';
  localize(fields);
  if (['checkout', 'registration'].includes(step)) {
    if (step === 'checkout') prepareCheckout(state);
    if (step === 'checkout') form.elements.accepted.checked = Boolean(state.accepted);
    for (const [name, value] of Object.entries(state.contacts)) {
      if (form.elements.namedItem(name)) form.elements.namedItem(name).value = value;
    }
  }
  refreshTotal();
}

function refreshTotal() {
  const result = fields.querySelector('#live-total') || dialog.querySelector('.menu-summary:not([hidden]) output');
  if (result) result.value = usd.format(total());
  for (const stepper of fields.querySelectorAll('.quantity-stepper')) {
    const input = stepper.querySelector('input');
    const quantity = Number(input.value);
    stepper.closest('.menu-card').classList.toggle('is-selected', quantity > 0 && input.validity.valid);
    for (const button of stepper.querySelectorAll('button')) {
      const atLimit = button.dataset.quantityStep === '1' ? quantity >= Number(input.max) : quantity <= Number(input.min);
      button.setAttribute('aria-disabled', String(atLimit));
    }
  }
}

function openFlow(key, item) {
  const city = cities[key];
  const guests = ['custom', 'weddings'].includes(key) ? 8 : 0;
  const steps = city ? ['registration'] : key === 'weddings' ? ['date', 'guests', 'package', 'checkout'] :
    key === 'custom' ? ['date', 'guests', 'menu', 'checkout'] : ['date', 'menu', 'checkout'];
  state = { key, city, guests, steps, index: 0, date: '', cursor: initialMonth, order: {}, contacts: {}, payment: 'online', package: key === 'weddings' ? item : '', caviar: false };
  const product = menus[key]?.find(entry => entry.id === item);
  if (product) state.order[item] = { size: defaultSize(product), qty: 1 };
  saveDraft();
  renderStep();
  dialog.showModal();
  loadAvailability();
}

function updateInputs() {
  const data = new FormData(form);
  const step = state.steps[state.index];
  if (step === 'menu') {
    for (const item of menus[state.key]) {
      state.order[item.id] = { size: Number(data.get('size-' + item.id)), qty: Number(data.get('qty-' + item.id)) };
    }
  }
  if (step === 'package') {
    state.package = data.get('package');
    state.caviar = data.has('caviar');
  }
  if (step === 'guests' && Number(data.get('guests')) > 0 && Number(data.get('guests')) <= 500) {
    state.guests = Number(data.get('guests'));
  }
  if (step === 'checkout') {
    state.payment = data.get('payment');
    state.accepted = data.has('accepted');
    fields.querySelector('#amounts').innerHTML = amounts();
    localize(fields.querySelector('#amounts'));
  }
  if (step === 'checkout' || step === 'registration') {
    for (const name of ['name', 'phone', 'email', 'address', 'notes']) state.contacts[name] = data.get(name) || '';
  }
  saveDraft();
  refreshTotal();
}

document.addEventListener('click', event => {
  const flow = event.target.closest('[data-flow]');
  if (flow) openFlow(flow.dataset.flow, flow.dataset.item);
  const toggle = event.target.closest('[data-language]');
  if (toggle) switchLanguage(toggle.dataset.language);
  const draft = event.target.closest('[data-draft]');
  if (draft?.dataset.draft === 'resume') {
    const stored = savedDraft();
    if (!stored || !Object.hasOwn(flowNames, stored.key)) return;
    state = { ...stored, contacts: {}, cursor: new Date(stored.cursor) };
    renderStep();
    dialog.showModal();
    loadAvailability();
  }
  if (draft?.dataset.draft === 'remove') {
    sessionStorage.removeItem('mt-reservation');
    route();
  }
  const day = event.target.closest('[data-date]');
  if (day) {
    state.date = day.dataset.date;
    saveDraft();
    fields.querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed', 'false');
    day.setAttribute('aria-pressed', 'true');
    fields.querySelector('.form-error').textContent = '';
    delete fields.querySelector('.form-error').dataset.dateNotice;
    loadAvailability();
  }
  const month = event.target.closest('[data-month]');
  if (month) {
    state.cursor = new Date(state.cursor.getFullYear(), state.cursor.getMonth() + Number(month.dataset.month), 1);
    renderStep();
    loadAvailability();
    fields.querySelector('[data-month="' + month.dataset.month + '"]:not(:disabled)')?.focus();
  }
});
document.querySelector('#close').addEventListener('click', () => dialog.close());
back.addEventListener('click', () => { updateInputs(); state.index--; saveDraft(); renderStep(); loadAvailability(); });
form.addEventListener('input', updateInputs);
fields.addEventListener('click', event => {
  const button = event.target.closest('[data-quantity-step]');
  if (!button || button.getAttribute('aria-disabled') === 'true') return;
  const input = button.closest('.quantity-stepper').querySelector('input');
  const quantity = Math.trunc(Number(input.value)) + Number(button.dataset.quantityStep);
  input.value = Math.max(Number(input.min), Math.min(Number(input.max), quantity));
  updateInputs();
});
const checkoutRecovery = document.querySelector('#checkout-recovery');
let recovery;
let registrationAttempt;

async function checkoutControl(action, reference = '') {
  const reply = await fetch('/api/checkout', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, reference }) });
  if (!reply.ok) throw new Error('checkout');
  return reply.json();
}

function prepareCheckout(draft) {
  if (!draft.attempt) {
    draft.attempt = Promise.resolve().then(() => navigator.locks.request('mt-checkout-prepare', () => checkoutControl('prepare')))
      .catch(() => { delete draft.attempt; return null; });
  }
  return draft.attempt;
}

function showCheckoutRecovery() {
  checkoutRecovery.hidden = !['completed', 'expired'].includes(recovery?.state);
  if (checkoutRecovery.hidden) return;
  checkoutRecovery.innerHTML = '<p>' + (recovery.state === 'completed' ?
    'Այս պատվերն արդեն ուղարկված է։' : 'Պատվերի կրկնման ժամկետն ավարտվել է։') + '</p><div class="actions">' +
    (recovery.state === 'completed' ? '<button class="button primary" data-checkout-resume>Բացել պատվերը</button>' : '') +
    '<button class="button outline" data-checkout-new>Սկսել նոր պատվեր</button></div>';
  localize(checkoutRecovery);
}

async function refreshCheckoutRecovery() {
  try { recovery = await checkoutControl('current'); showCheckoutRecovery(); }
  catch { /* An unavailable connection does not discard the current attempt. */ }
}

function openBookingResult(result) {
  if (result.cart) BoardCart.remember(result.cart);
  if (!result.cart) sessionStorage.removeItem('mt-reservation');
  location.assign(localizedPath('order/' + result.token));
}

checkoutRecovery.addEventListener('click', async event => {
  const button = event.target.closest('button');
  if (!button || button.disabled || !recovery?.attempt) return;
  button.disabled = true;
  try {
    if (button.hasAttribute('data-checkout-new')) {
      recovery = await checkoutControl('new', recovery.attempt);
      showCheckoutRecovery();
    } else {
      const result = await checkoutControl('recover', recovery.attempt);
      if (result.token) openBookingResult(result);
      else button.closest('div').previousElementSibling.textContent = translate(
        result.status === 'waitlisted' ? 'Դուք սպասման ցուցակում եք։' : 'Գրանցման հայտը ստացվել է։');
    }
  } catch { await refreshCheckoutRecovery(); }
  finally { button.disabled = false; }
});
form.addEventListener('submit', async event => {
  event.preventDefault();
  if (next.hidden || next.disabled) return;
  updateInputs();
  const step = state.steps[state.index];
  const error = fields.querySelector('.form-error');
  if (step === 'date') {
    if (!state.date || !availability.get(state.key + state.date)) {
      error.textContent = translate('Ընտրեք հասանելի ամսաթիվ։');
      return;
    }
    const current = state, selected = state.date;
    next.disabled = true;
    await loadAvailability();
    next.disabled = false;
    if (state !== current || !dialog.open || state.date !== selected || state.steps[state.index] !== 'date') return;
  }
  if (step === 'menu' && !lines().length) {
    error.textContent = translate('Ավելացրեք առնվազն մեկ ուտեստ։');
    return;
  }
  if (step === 'checkout' || step === 'registration') {
    bookingSubmitting = true;
    next.disabled = true;
    back.disabled = true;
    try {
      const { key, date, payment, contacts, accepted, guests, order, caviar } = state;
      const requestBody = JSON.stringify(state.boardItems ? {
          key: 'boards', locale: language, date: state.date, payment: state.payment, contacts: state.contacts,
          accepted: state.accepted, expected_total: state.boardTotals.total, expected_deposit: quotedDeposit(),
          items: state.boardItems.map(({ sku, variant, quantity }) => ({ sku, variant, quantity }))
        } : { key, locale: language, date, payment, contacts, accepted, guests, order, package: state.package, caviar,
              expected_deposit: state.city ? undefined : quotedDeposit() });
      const headers = { 'Content-Type': 'application/json' };
      if (step === 'registration') {
        if (registrationAttempt?.body !== requestBody) {
          const bytes = crypto.getRandomValues(new Uint8Array(32));
          registrationAttempt = { body: requestBody, key: Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('') };
        }
        headers['Idempotency-Key'] = registrationAttempt.key;
      } else {
        const attempt = await prepareCheckout(state);
        if (!attempt) throw new Error('checkout');
        headers['Checkout-Attempt'] = attempt.attempt;
      }
      const response = await fetch('/api/bookings', {
        method: 'POST',
        headers,
        body: requestBody
      });
      const result = await response.json();
      if (!response.ok) {
        error.textContent = translate({area:'Փորձնական սպասարկման ZIP կոդերն են 90012, 90024 և 90028։',
          capacity:unavailableDate, date:unavailableDate, rate_limit:'Չափազանց շատ հարցումներ են ուղարկվել։ Փորձեք մեկ րոպեից։',
          campaign_closed:'Պատվերներն ավարտվել են։', date_conflict:'Այս ապրանքների առաքման օրերը չեն համընկնում։',
          price_changed:'Գները փոխվել են։ Վերանայեք զամբյուղը։', items:'Ապրանքի հասանելիությունը փոխվել է։ Վերանայեք զամբյուղը։',
          checkout_attempt:'Փակեք այս ձևը և ստուգեք պատվերի ընթացիկ վիճակը։',
          checkout_conflict:'Այս պատվերն արդեն ուղարկված է։',
          smtp_test_checkout:'Ստուգեք փորձնական տվյալները և անհրաժեշտության դեպքում կրկին հաստատեք փորձնական պատվերը։'}[result.error] || 'Չհաջողվեց ուղարկել հայտը։');
        if (response.status === 409) refreshCheckoutRecovery();
        if (result.error === 'price_changed') {
          bookingSubmitting = false;
          refreshDepositRates();
        }
        if (['date', 'capacity', 'date_conflict'].includes(result.error)) {
          recoverDate(dateMessages.get(state.key + state.date));
          bookingSubmitting = false;
          loadAvailability({ checkSelected: false });
          return;
        }
        if (state.boardItems && ['items', 'price_changed', 'campaign_closed'].includes(result.error)) {
          dialog.addEventListener('close', () => {
            loadBoardCatalog();
            refreshPromotions();
            loadBoardDates(state.date.slice(0, 7));
          }, { once: true });
        }
        return;
      }
      if (result.token) {
        openBookingResult(result);
        return;
      }
      registrationAttempt = undefined;
      fields.textContent = translate(result.status === 'waitlisted' ? 'Դուք սպասման ցուցակում եք։' : 'Գրանցման հայտը ստացվել է։');
      next.hidden = true;
      back.hidden = true;
    } catch {
      error.textContent = translate('Չհաջողվեց ուղարկել հայտը։');
      refreshCheckoutRecovery();
    } finally {
      bookingSubmitting = false;
      next.disabled = false;
      back.disabled = false;
    }
    return;
  }
  state.index = step === 'date' && state.resumeIndex ? state.resumeIndex : state.index + 1;
  delete state.resumeIndex;
  saveDraft();
  renderStep();
  fields.querySelector('.menu-intro h3, input, select, .day:not(:disabled)')?.focus();
  if (state.steps[state.index] === 'checkout') {
    loadAvailability();
    refreshDepositRates();
  }
});
function switchLanguage(locale) {
  if (next.disabled || !Object.hasOwn(locales, locale)) return;
  const path = location.pathname.split('/').slice(2).join('/');
  language = locale;
  if (!location.pathname.startsWith('/admin/')) history.replaceState(null, '', localizedPath(path) + location.search);
  document.cookie = 'mt_locale=' + language + '; Path=/; SameSite=Lax; Max-Age=31536000';
  for (const link of document.querySelectorAll('a[href^="/hy/"],a[href^="/en/"],a[href^="/ru/"]')) {
    link.pathname = localizedPath(link.pathname.split('/').slice(2).join('/'));
  }
  applyLanguage();
  route();
  showCheckoutRecovery();
  if (boardDrawer.open) renderBoardDrawer();
  if (dialog.open && !next.hidden) {
    const dateNotice = fields.querySelector('.form-error')?.dataset.dateNotice;
    renderStep();
    if (dateNotice) {
      if (state.boardItems) recoverDate();
      else showUnavailableDate();
    }
  }
  refreshBookingCalendars();
}
languageSelect.addEventListener('change', () => switchLanguage(languageSelect.value));
applyLanguage();
route();
initializeBoardStore();
refreshCheckoutRecovery();
window.addEventListener('pageshow', event => { if (event.persisted) refreshCheckoutRecovery(); });
refreshDepositRates();
if (['boards', 'cart', 'checkout'].includes(activeRoute)) loadBoardCatalog();
if (!promotions && ['home', 'seasonal', 'cart', 'checkout'].includes(activeRoute)) refreshPromotions();
if (!isCampaignPreview()) {
  const checkPromotions = () => { if (!document.hidden) refreshPromotions(); };
  setInterval(checkPromotions, 60000);
  document.addEventListener('visibilitychange', checkPromotions);
}
