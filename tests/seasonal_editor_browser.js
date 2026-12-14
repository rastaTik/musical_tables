const assert = (test, message) => { if (!test) throw new Error(message); };
const waitFor = async (ready) => {
  for (let i = 0; i < 70; i++) {
    if (ready()) return;
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  throw new Error('Timed out waiting for editor');
};
const findButton = (parent, text) => [...parent.querySelectorAll('button')].find(button => button.textContent === text);
const fill = (input, value) => {
  input.value = value;
  input.dispatchEvent(new Event('input', { bubbles: true }));
};
if (mode === 'preview') {
  assert(document.querySelector('#homepage-announcement').textContent.includes('Administrators only'), 'private preview banner');
  assert(document.querySelector('.hero-layer.is-visible h1').textContent === 'Browser New Year', 'preview title');
  assert(document.querySelector('.hero-layer.is-visible .promotion-price').textContent.includes('150'), 'preview price');
  assert(document.querySelector('.hero-layer.is-visible [aria-disabled="true"]'), 'preview checkout is disabled');
  return 'PASS';
}
if (mode === 'public') {
  const hero = document.querySelector('.hero-layer.is-visible');
  assert(hero.querySelector('h1').textContent === 'Browser New Year', 'published title');
  assert(hero.querySelector('.promotion-price').textContent.includes('150'), 'published price');
  assert(hero.querySelector('img').getAttribute('src') === '/' + photograph, 'published image');
  const order = hero.querySelector('.actions a');
  assert(order.textContent === 'Order Now' && order.pathname === '/en/seasonal/' + offer, 'published checkout link');
  return 'PASS';
}

const root = document.querySelector('#seasonal-editor');
assert(root && document.documentElement.scrollWidth <= innerWidth, 'editor and responsive layout');
assert(root.querySelectorAll('[data-section]').length === 5, 'five sections');
assert(!root.querySelector('.seasonal-advanced').open, 'advanced settings collapsed');
if (mode === 'native-preview') {
  findButton(root, 'Preview').click();
  return 'WAIT';
}
if (mode === 'hy' || mode === 'ru') {
  const expected = mode === 'hy' ? 'Վերնագիր և նկարագրություն' : 'Название и описание';
  assert(document.documentElement.lang === mode && root.querySelector('[data-section="story"] h2').textContent === expected, 'localized editor');
  return 'PASS';
}

const nativeFetch = window.fetch.bind(window);
let saved;
window.fetch = async (...args) => {
  const result = await nativeFetch(...args);
  if (result.redirected && new URL(result.url).pathname.startsWith('/admin/seasonal/')) {
    saved = result.url;
    return new Response('{}');
  }
  return result;
};
if (mode === 'publish') {
  findButton(root, 'Publish').click();
  await waitFor(() => saved);
  return saved;
}

findButton(root, 'Publish').click();
assert(!root.querySelector('[data-section="image"] [role="alert"]').hidden, 'required image feedback');
const image = root.querySelector('[data-section="image"]');
const firstImage = image.querySelector('img');
function drop(encoded, name) {
  const transfer = new DataTransfer();
  const bytes = Uint8Array.from(atob(encoded), char => char.charCodeAt(0));
  transfer.items.add(new File([bytes], name + '.png', {type: 'image/png'}));
  image.querySelector('.seasonal-drop').dispatchEvent(new DragEvent('drop', {bubbles: true, dataTransfer: transfer}));
}
drop(photo1, 'fixture-first');
await waitFor(() => !firstImage.hidden);
const original = firstImage.src;
drop(photo2, 'fixture-replacement');
await waitFor(() => firstImage.src !== original);
const title = root.querySelector('[data-section="story"]');
const tabs = scope => [...scope.querySelectorAll('[role="tab"]')];
const names = ['Ամանորյա առաջարկ', 'Browser New Year', 'Новогоднее предложение'];
for (const [i, tab] of tabs(title).entries()) {
  tab.click();
  fill(title.querySelector('input'), names[i]);
  fill(title.querySelector('textarea'), 'Description ' + names[i]);
}
tabs(title)[1].click();
assert(title.querySelector('input').value === names[1] && tabs(title).every(tab => tab.dataset.complete === 'true'), 'tab values retained');

const products = root.querySelector('[data-section="products"]');
findButton(products, 'Add product').click();
const product = products.querySelector('.seasonal-product');
for (const [i, tab] of tabs(product.querySelector('.seasonal-product-body')).entries()) {
  tab.click();
  fill(product.querySelector('.seasonal-product-body input:not([type="file"])'), names[i]);
  fill(product.querySelector('.seasonal-product-body textarea'), 'Product ' + names[i]);
}
const firstPrice = product.querySelector('[inputmode="decimal"]');
fill(firstPrice, '-150.00');
findButton(root, 'Save Draft').click();
assert(!products.querySelector('[role="alert"]').hidden && title.querySelector('input').value === names[1],
    'invalid price feedback preserves entered content');
fill(firstPrice, '150.00');
const catalog = products.querySelector('select');
catalog.selectedIndex = 1;
findButton(products, 'Add selected product').click();
assert(products.querySelectorAll('.seasonal-product').length === 2, 'catalog product added');
for (const amount of products.querySelectorAll('.seasonal-product:nth-child(2) [inputmode="decimal"]')) fill(amount, '170.00');
const schedule = root.querySelector('[data-section="schedule"]');
const [displayStart, displayEnd] = schedule.querySelectorAll('input[type="date"]');
fill(displayStart, today);
fill(displayEnd, today);
findButton(schedule, 'Add date').click();
fill(schedule.querySelector('.seasonal-fulfillment input'), tomorrow);

let previewed;
HTMLFormElement.prototype.submit = function () {
  if (!this.action.includes('/preview')) throw new Error('Unexpected form submission');
  nativeFetch(this.action, {method: 'POST', body: new URLSearchParams(new FormData(this))})
    .then(async response => { previewed = [response.status, await response.text()]; });
};
findButton(root, 'Preview').click();
await waitFor(() => previewed);
assert(previewed[0] === 200 && previewed[1].includes('Browser New Year'), 'unsaved preview response');
findButton(root, 'Save Draft').click();
await waitFor(() => saved);
return saved;
