const assert = (value, detail) => { if (!value) throw new Error(detail); };
const wait = async (ready) => {
  for (let i = 0; i < 90; i++) {
    if (ready()) return;
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  throw new Error('Timed out');
};

if (mode === 'hero') {
  const hero = document.querySelector('.hero-layer.is-visible');
  assert(hero.querySelector('h1').textContent === 'Christmas & New Year Collection', 'Homepage title');
  assert(hero.querySelector('.promotion-price').textContent.includes('150'), 'Homepage price');
  assert(hero.querySelector('img').getAttribute('src') === '/' + photo, 'Homepage photo');
  const order = hero.querySelector('.actions a');
  assert(order.textContent === 'Order Now' && order.pathname === '/en/seasonal/' + slug, 'Homepage order CTA');
  return 'PASS';
}

const form = document.querySelector('#compact-offer');
assert(form && innerWidth === 834 && innerHeight === 850, 'actual compact page and viewport');
assert([...form.elements].filter(e => e.matches('input,textarea,select')).map(e => e.name).join(',') ===
  'title,description,price,priority,start,end,promote', 'exact visible control order');
assert(!document.querySelector('dialog[open]'), 'dialogs closed initially');
assert(form.querySelector('.offer-actions a').pathname === '/admin/seasonal', 'Cancel returns to offers');
const live = window.fetch.bind(window);
let saved;
window.fetch = async (...args) => {
  const response = await live(...args);
  if (response.redirected) {
    saved = response.url;
    return new Response('{}');
  }
  return response;
};

if (mode === 'create') {
  document.querySelector('#offer-empty').click();
  assert(document.querySelector('#offer-photos[open] input[type=file]'), 'photo picker and upload');
  document.querySelector('#offer-photos img[src="/boards-editorial.jpg"]').closest('button').click();
  document.querySelector('#offer-replace').click();
  const input = document.querySelector('#offer-photos input[type=file]');
  const transfer = new DataTransfer();
  transfer.items.add(new File([Uint8Array.from(atob(png), c => c.charCodeAt(0))], 'fixture.png', {type:'image/png'}));
  input.files = transfer.files;
  input.dispatchEvent(new Event('change'));
  await wait(() => document.querySelector('#offer-image').getAttribute('src').startsWith('/campaign-'));
  for (const [key, value] of Object.entries({title:'Christmas & New Year Collection',
    description:'A beautiful selection of festive cheese and fruit boards.', price:'150.00', priority:'2', start, end})) {
    form.elements[key].value = value;
    form.elements[key].dispatchEvent(new Event('input'));
  }
  form.elements.promote.click();
  assert(!form.elements.promote.checked, 'Homepage visibility switch off');
  form.elements.promote.click();
  form.querySelector('[value=save]').click();
  await wait(() => saved);
  return saved;
}
assert(form.elements.title.value === 'Christmas & New Year Collection' && form.elements.promote.checked, 'draft values restored');
form.querySelector('[value=publish]').click();
const review = document.querySelector('#offer-review[open]');
assert(review && review.querySelectorAll('fieldset').length === 2 && review.querySelector('input[type=date]'), 'contextual translation and fulfillment review');
for (const fieldset of review.querySelectorAll('fieldset')) {
  fieldset.querySelector('input').value = fieldset.lang === 'ru' ? 'Новый год' : 'Ամանոր';
  fieldset.querySelector('textarea').value = 'Festive boards';
  fieldset.querySelectorAll('input,textarea').forEach(field => field.dispatchEvent(new Event('input')));
}
review.querySelector('button.primary').click();
await wait(() => saved);
return saved;
