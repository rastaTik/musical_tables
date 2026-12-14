(() => {
  const { values, copy, common, languages, locale, identity, files } =
    JSON.parse(document.querySelector('#compact-offer-data').textContent);
  const form = document.querySelector('#compact-offer');
  const image = document.querySelector('#offer-image');
  const emptyPhoto = document.querySelector('#offer-empty');
  const photoState = document.querySelector('#offer-photo-state');
  const message = document.querySelector('#offer-error');
  const photoDialog = document.querySelector('#offer-photos');
  const review = document.querySelector('#offer-review');
  const fields = form.elements;
  const localeKeys = Object.keys(languages);

  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function action(text, handler, primary = false) {
    const button = el('button', text, primary ? 'primary' : '');
    button.type = 'button';
    button.addEventListener('click', handler);
    return button;
  }

  function heading(dialog, text) {
    const title = el('h2', text);
    title.id = dialog.id + '-heading';
    dialog.setAttribute('aria-labelledby', title.id);
    return title;
  }

  function field(label, input) {
    const wrapper = el('label', '', 'offer-field');
    wrapper.append(el('span', label), input);
    return wrapper;
  }

  function selectPhoto(name) {
    values.image = name;
    image.hidden = !name;
    emptyPhoto.hidden = Boolean(name);
    photoState.hidden = !name;
    if (name) image.src = '/' + name;
  }

  function photoPicker() {
    const input = el('input');
    input.type = 'file';
    input.accept = 'image/jpeg,image/png';
    const status = el('p');
    status.setAttribute('role', 'status');
    const library = el('div', '', 'offer-library');
    for (const [index, name] of files.entries()) {
      const tile = action('', () => { selectPhoto(name); photoDialog.close(); });
      tile.setAttribute('aria-label', common.photograph + ' ' + (index + 1));
      const photo = el('img');
      photo.src = '/' + name;
      photo.alt = '';
      photo.loading = 'lazy';
      tile.append(photo);
      library.append(tile);
    }
    input.addEventListener('change', async () => {
      const file = input.files[0];
      if (!file) return;
      if (!['image/jpeg', 'image/png'].includes(file.type) || file.size > 8388608) {
        status.textContent = common.upload_error;
        return;
      }
      input.disabled = true;
      status.textContent = common.uploading;
      try {
        const response = await fetch('/admin/seasonal/upload', {
          method: 'POST', headers: { 'Content-Type': file.type }, body: file
        });
        if (!response.ok) throw new Error();
        const { filename } = await response.json();
        files.unshift(filename);
        selectPhoto(filename);
        photoDialog.close();
      } catch {
        status.textContent = common.upload_error;
      } finally {
        input.disabled = false;
      }
    });
    const actions = el('div', '', 'offer-dialog-actions');
    actions.append(action(copy.cancel, () => photoDialog.close()));
    photoDialog.replaceChildren(heading(photoDialog, common.library), input, status, library, actions);
    photoDialog.showModal();
  }

  function refreshDate(control) {
    const [year, month, day] = control.value.split('-');
    control.nextElementSibling.querySelector('output').textContent =
      year ? `${day}.${month}.${year.slice(-2)}` : '—';
  }

  function readFields() {
    values.title[locale] = fields.title.value.trim();
    values.description[locale] = fields.description.value.trim();
    values.price = fields.price.value.trim();
    values.priority = Number(fields.priority.value);
    values.start = fields.start.value;
    values.end = fields.end.value;
    values.promote = fields.promote.checked;
  }

  function error(fieldName, target = message) {
    target.textContent = common['error_' + fieldName] || common.error_save;
    target.hidden = false;
  }

  async function save(intent, target = message) {
    const buttons = [...form.querySelectorAll('button[type=submit]'), ...review.querySelectorAll('button')];
    buttons.forEach(button => { button.disabled = true; });
    try {
      const body = new URLSearchParams({ compact: JSON.stringify(values), intent });
      const response = await fetch('/admin/seasonal/' + identity + '?lang=' + locale, { method: 'POST', body });
      if (response.redirected && response.ok && new URL(response.url).pathname.startsWith('/admin/seasonal/')) {
        location.assign(response.url);
        return;
      }
      const data = await response.json().catch(() => ({}));
      error(data.field || 'save', target);
    } catch {
      error('save', target);
    } finally {
      buttons.forEach(button => { button.disabled = false; });
    }
  }

  function reviewOffer(missing, needsDelivery) {
    const entries = el('div', '', 'offer-review-fields');
    for (const code of missing) {
      const group = el('fieldset');
      group.append(el('legend', languages[code]));
      for (const key of ['title', 'description']) {
        const input = el(key === 'title' ? 'input' : 'textarea');
        input.required = true;
        input.lang = code;
        input.maxLength = key === 'title' ? 120 : 1200;
        input.value = values[key][code];
        input.addEventListener('input', () => { values[key][code] = input.value.trim(); });
        group.append(field(key === 'title' ? copy.name : copy.description, input));
      }
      entries.append(group);
    }
    let delivery;
    if (needsDelivery) {
      delivery = el('input');
      delivery.type = 'date';
      delivery.required = true;
      const afterStart = new Date((values.customOrderStart || values.start) + 'T12:00:00Z');
      afterStart.setUTCDate(afterStart.getUTCDate() + 1);
      delivery.min = afterStart.toISOString().slice(0, 10);
      delivery.value = values.end >= delivery.min ? values.end : delivery.min;
      entries.append(field(copy.delivery, delivery));
    }
    const status = el('p', '', 'offer-error');
    status.hidden = true;
    status.setAttribute('role', 'alert');
    const actions = el('div', '', 'offer-dialog-actions');
    actions.append(action(copy.cancel, () => review.close()), action(copy.confirm, () => {
      if ([...entries.querySelectorAll('input,textarea')].some(input => !input.reportValidity())) return;
      if (delivery) values.fulfillment = [delivery.value];
      save('publish', status);
    }, true));
    review.replaceChildren(heading(review, copy.review), entries, status, actions);
    review.showModal();
  }

  for (const key of ['title', 'description']) fields[key].value = values[key][locale];
  for (const key of ['price', 'priority', 'start', 'end']) fields[key].value = values[key];
  fields.promote.checked = values.promote;
  for (const key of ['start', 'end']) {
    refreshDate(fields[key]);
    fields[key].addEventListener('input', () => refreshDate(fields[key]));
  }
  selectPhoto(values.image);
  for (const id of ['offer-empty', 'offer-replace']) document.querySelector('#' + id).addEventListener('click', photoPicker);
  form.addEventListener('submit', event => {
    event.preventDefault();
    message.hidden = true;
    readFields();
    if (event.submitter?.value !== 'publish') { save('save'); return; }
    if (!values.image) { error('image'); emptyPhoto.focus(); return; }
    if (!values.title[locale] || !values.description[locale]) { error('story'); return; }
    if (!/^\d{1,5}(?:[.,]\d{1,2})?$/.test(values.price) || Number(values.price.replace(',', '.')) <= 0 ||
      Number(values.price.replace(',', '.')) > 10000) { error('products'); fields.price.focus(); return; }
    if (!values.start || !values.end || values.start > values.end) { error('schedule'); fields.start.focus(); return; }
    const missing = localeKeys.filter(code => !values.title[code] || !values.description[code]);
    const needsDelivery = !values.fulfillment.length ||
      values.fulfillment.some(day => day <= (values.customOrderStart || values.start));
    if (missing.length || needsDelivery) reviewOffer(missing, needsDelivery);
    else save('publish');
  });
})();
