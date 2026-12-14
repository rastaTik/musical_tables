(() => {
  const root = document.querySelector('#seasonal-editor');
  if (!root) return;
  const { item, identity, files, catalog, copy, languages, locale, issue } =
    JSON.parse(document.querySelector('#seasonal-editor-data').textContent);
  const locales = Object.keys(languages);
  item.promote ??= true;
  const emptyCopy = () => Object.fromEntries(locales.map(code => [code, '']));
  const id = () => crypto.randomUUID().slice(0, 13).replace('-', '');
  const newVariant = () => ({ id: id(), name: { hy: 'Ստանդարտ', en: 'Standard', ru: 'Стандарт' },
    price: 0, serves: null, available: true });
  const newProduct = () => ({ id: id(), name: emptyCopy(), summary: emptyCopy(), description: emptyCopy(),
    ingredients: emptyCopy(), allergens: emptyCopy(), photos: [], limit: 100, visible: true, available: true,
    variants: [newVariant()] });
  const currentTitle = () => item.title[locale] || item.title.en || copy.untitled;
  const prices = new WeakMap();
  const errors = new Map();
  const pending = new Set();
  const route = '/admin/seasonal/' + identity;
  let useDisplay = item.state === 'draft' && !item.order_start && !item.order_end;
  let busy = false;

  function node(tag, text, className) {
    const result = document.createElement(tag);
    if (text) result.textContent = text;
    if (className) result.className = className;
    return result;
  }
  function button(text, action, primary = false) {
    const result = node('button', text, 'button ' + (primary ? 'primary' : 'outline'));
    result.type = 'button';
    result.addEventListener('click', action);
    return result;
  }
  function field(label, control) {
    const wrapper = node('label', label);
    wrapper.append(control);
    return wrapper;
  }
  function input(label, value, change, options = {}) {
    const control = node(options.rows ? 'textarea' : 'input');
    Object.assign(control, options);
    control.value = value ?? '';
    control.addEventListener('input', () => { change(control.value); refreshSummary(); });
    return field(label, control);
  }
  function check(label, value, change) {
    const control = node('input');
    control.type = 'checkbox';
    control.checked = value;
    control.addEventListener('change', () => change(control.checked));
    const wrap = node('label', '', 'seasonal-check');
    wrap.append(control, document.createTextNode(label));
    return wrap;
  }
  function details(title) {
    const group = node('details', '', 'seasonal-details');
    group.append(node('summary', title));
    return group;
  }
  function group(className = 'seasonal-field-grid') {
    return node('div', '', className);
  }

  function section(key) {
    const area = node('section', '', 'seasonal-section');
    area.dataset.section = key;
    area.append(node('h2', copy[key]));
    const message = node('p', '', 'seasonal-error');
    message.hidden = true;
    message.tabIndex = -1;
    message.setAttribute('role', 'alert');
    area.append(message);
    errors.set(key, message);
    return area;
  }
  function translationTabs(fields) {
    const wrapper = group('seasonal-localized');
    const list = group('seasonal-language-tabs');
    const panel = group('seasonal-language-panel');
    const panelId = 'language-panel-' + id();
    panel.id = panelId;
    panel.setAttribute('role', 'tabpanel');
    list.setAttribute('role', 'tablist');
    let active = locale;
    const tabs = locales.map((code, index) => {
      const tab = button(languages[code], () => select(code));
      tab.id = panelId + '-' + code;
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-controls', panelId);
      tab.addEventListener('keydown', event => {
        const target = { ArrowLeft: (index + 2) % 3, ArrowRight: (index + 1) % 3, Home: 0, End: 2 }[event.key];
        if (target === undefined) return;
        event.preventDefault();
        select(locales[target]);
        tabs[target].focus();
      });
      list.append(tab);
      return tab;
    });
    function update() {
      for (let i = 0; i < locales.length; i++) {
        const code = locales[i];
        const tab = tabs[i];
        tab.setAttribute('aria-selected', code === active);
        tab.tabIndex = code === active ? 0 : -1;
        const required = fields.filter(entry => entry.required);
        const complete = required.every(entry => entry.value[code]?.trim());
        tab.dataset.complete = required.length ? String(complete) : '';
        tab.setAttribute('aria-label', languages[code] + (required.length ? ' · ' + copy[complete ? 'complete' : 'incomplete'] : ''));
      }
    }
    function select(code) {
      active = code;
      update();
      panel.setAttribute('aria-labelledby', panelId + '-' + code);
      panel.replaceChildren(...fields.map(entry => input(copy[entry.key], entry.value[code], value => {
        entry.value[code] = value;
        update();
      }, { ...(entry.rows ? { rows: entry.rows } : {}), maxLength: entry.max, lang: code })));
    }
    wrapper.append(list, panel);
    select(active);
    return wrapper;
  }

  function upload(file, progress) {
    return new Promise((resolve, reject) => {
      if (!['image/jpeg', 'image/png'].includes(file?.type) || file.size > 8388608) { reject(); return; }
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/admin/seasonal/upload');
      xhr.responseType = 'json';
      xhr.timeout = 30000;
      xhr.setRequestHeader('Content-Type', file.type);
      xhr.upload.onprogress = event => { if (event.lengthComputable) progress.value = event.loaded / event.total; };
      xhr.onload = () => xhr.status === 201 && xhr.response?.filename ? resolve(xhr.response.filename) : reject();
      xhr.onerror = xhr.ontimeout = reject;
      xhr.send(file);
    });
  }
  function photoPicker(label, initial, change, compact = false) {
    let selected = initial;
    const container = group('seasonal-photo' + (compact ? ' compact' : ''));
    const drop = group('seasonal-drop');
    const image = node('img');
    image.alt = '';
    const instruction = node('p', copy.drop);
    const picker = node('input');
    picker.type = 'file';
    picker.accept = 'image/jpeg,image/png';
    picker.hidden = true;
    const choose = button(copy.choose, () => picker.click());
    const clear = button(copy.remove_image, () => select(''));
    const library = details(copy.library);
    const tiles = group('seasonal-library');
    library.append(tiles);
    const status = node('p', '', 'seasonal-upload-status');
    status.setAttribute('role', 'status');
    const progress = node('progress');
    progress.max = 1;
    progress.hidden = true;

    function draw() {
      image.hidden = !selected;
      if (selected) image.src = '/' + selected;
      choose.textContent = selected ? copy.replace : copy.choose;
      clear.hidden = !selected;
    }
    function select(value) {
      selected = change(value) ?? value;
      draw();
      refreshSummary();
    }
    async function accept(file) {
      if (!file || pending.has(container)) return;
      pending.add(container);
      choose.disabled = clear.disabled = true;
      updateButtons();
      progress.removeAttribute('value');
      progress.hidden = false;
      status.textContent = copy.uploading;
      try {
        const filename = await upload(file, progress);
        files.unshift(filename);
        select(filename);
        status.textContent = copy.uploaded;
      } catch {
        status.textContent = copy.upload_error;
      } finally {
        pending.delete(container);
        choose.disabled = clear.disabled = false;
        updateButtons();
        picker.value = '';
        progress.hidden = true;
      }
    }
    library.addEventListener('toggle', () => {
      if (library.open) tiles.replaceChildren(...files.map((name, index) => {
        const tile = button('', () => { select(name); library.open = false; });
        tile.setAttribute('aria-label', copy.photograph + ' ' + (index + 1));
        const thumb = node('img');
        thumb.alt = '';
        thumb.loading = 'lazy';
        thumb.src = '/' + name;
        tile.append(thumb);
        return tile;
      }));
    });
    picker.addEventListener('change', () => accept(picker.files[0]));
    drop.addEventListener('dragover', event => { event.preventDefault(); drop.classList.add('dragging'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('dragging'));
    drop.addEventListener('drop', event => {
      event.preventDefault();
      drop.classList.remove('dragging');
      accept(event.dataTransfer.files[0]);
    });
    const actions = group('seasonal-actions');
    actions.append(choose, clear);
    drop.append(image, instruction, picker, actions, progress, status);
    if (label) container.append(node('p', label, 'seasonal-input-title'));
    container.append(drop, library);
    draw();
    return container;
  }

  function localizedField(key, value, max, rows = 0, required = true) {
    return { key, value, max, rows, required };
  }

  function setProductPhoto(product, index, value) {
    if (value) product.photos[index] = value;
    else product.photos.splice(index, 1);
    return product.photos[index] || '';
  }

  function priceText(variant) {
    return prices.get(variant) ?? (variant.price ? (variant.price / 100).toFixed(2) : '');
  }
  function minorUnits(value) {
    const match = /^(\d{1,5})(?:[.,](\d{1,2}))?$/.exec(value.trim());
    return match ? Number(match[1]) * 100 + Number((match[2] || '').padEnd(2, '0')) : null;
  }
  const productList = group('seasonal-product-list');
  function drawProducts() {
    productList.replaceChildren(...item.products.map((product, index) => {
      const card = group('seasonal-product');
      const header = group('seasonal-actions seasonal-product-heading');
      header.append(node('h3', (product.name[locale] || product.name.en || copy.product + ' ' + (index + 1))));
      if (index > 0) header.append(button(copy.move_up, () => {
        [item.products[index - 1], item.products[index]] = [item.products[index], item.products[index - 1]];
        drawProducts();
      }));
      header.append(button(copy.remove, () => { item.products.splice(index, 1); drawProducts(); refreshSummary(); }));
      const main = group('seasonal-product-body');
      main.append(photoPicker(copy.product_photo, product.photos[0], value => setProductPhoto(product, 0, value), true),
        translationTabs([localizedField('name', product.name, 100), localizedField('description', product.description, 1000, 3)]));
      const variants = group('seasonal-variants');
      function drawVariants() {
        variants.replaceChildren(...product.variants.map((variant, position) => {
          const row = group('seasonal-variant');
          const amount = input(copy.price, priceText(variant), value => prices.set(variant, value), { inputMode: 'decimal', placeholder: '150.00' });
          const extra = details(copy.size);
          extra.append(translationTabs([localizedField('name', variant.name, 60)]),
            input(copy.serves + ' · ' + copy.optional, variant.serves, value => { variant.serves = value === '' ? null : Number(value); },
              { type: 'number', min: 1, max: 1000 }),
            check(copy.available, variant.available, value => { variant.available = value; }));
          if (product.variants.length > 1) {
            extra.append(button(copy.remove, () => { product.variants.splice(position, 1); drawVariants(); refreshSummary(); }));
          }
          row.append(amount, extra);
          return row;
        }));
      }
      drawVariants();
      const more = details(copy.details);
      const extraPhotos = group();
      function drawExtraPhotos() {
        extraPhotos.replaceChildren(...product.photos.slice(1).map((photo, position) =>
          photoPicker(copy.product_photo, photo, value => {
            setProductPhoto(product, position + 1, value);
            if (!value) drawExtraPhotos();
          }, true)));
        if (product.photos.length && product.photos.length < 6) extraPhotos.append(button(copy.add_photo, () => {
          const picker = photoPicker(copy.product_photo, '', value => {
            if (value && product.photos.length < 6) {
              product.photos.push(value);
              drawExtraPhotos();
            }
          }, true);
          extraPhotos.insertBefore(picker, extraPhotos.lastChild);
        }));
      }
      drawExtraPhotos();
      more.append(translationTabs([
        localizedField('summary', product.summary, 250, 2, false),
        localizedField('ingredients', product.ingredients, 500, 2, false),
        localizedField('allergens', product.allergens, 500, 2, false)
      ]), check(copy.visible, product.visible, value => { product.visible = value; }),
      check(copy.available, product.available, value => { product.available = value; }), extraPhotos);
      card.append(header, main, variants, button(copy.add_variant, () => {
        if (product.variants.length >= 12) return;
        product.variants.push(newVariant());
        drawVariants();
      }), input(copy.limit + ' · ' + copy.optional, product.limit === 100 ? '' : product.limit,
        value => { product.limit = value === '' ? 100 : Number(value); }, { type: 'number', min: 1, max: 100 }), more);
      return card;
    }));
  }

  const layout = group('seasonal-editor-layout');
  const form = group('seasonal-editor-content');
  const summary = node('aside', '', 'seasonal-summary');
  const summaryImage = node('img');
  summaryImage.alt = '';
  const summaryTitle = node('h2');
  const summaryPrice = node('p');
  const summaryDates = node('p');
  const summaryMessage = node('p', '', 'seasonal-error');
  summaryMessage.hidden = true;
  summaryMessage.tabIndex = -1;
  summaryMessage.setAttribute('role', 'alert');
  const actions = group('seasonal-summary-actions');
  const save = button(copy[item.state === 'draft' ? 'save_draft' : 'save'], () => submit('save'));
  const preview = button(copy.preview, () => submit('preview'));
  const publish = button(copy.publish, () => submit('publish'), true);
  actions.append(save, preview, publish);
  summary.append(summaryImage, summaryTitle, summaryPrice, summaryDates, actions, summaryMessage);
  layout.append(form, summary);
  root.append(layout);

  function updateButtons() {
    for (const control of [save, preview, publish]) control.disabled = busy || pending.size > 0;
    root.setAttribute('aria-busy', String(busy || pending.size > 0));
  }
  function refreshSummary() {
    summaryTitle.textContent = currentTitle();
    summaryImage.hidden = !item.image;
    if (item.image) summaryImage.src = '/' + item.image;
    const values = item.products.filter(p => p.visible && p.available).flatMap(p =>
      p.variants.filter(v => v.available).map(v => minorUnits(priceText(v)))).filter(price => price > 0);
    summaryPrice.textContent = values.length ? new Intl.NumberFormat(
      { hy: 'hy-AM', en: 'en-US', ru: 'ru-RU' }[locale], { style: 'currency', currency: 'USD' }).format(Math.min(...values) / 100) : '';
    summaryDates.textContent = [item.display_start, item.display_end].filter(Boolean).join(' – ');
  }
  const imageSection = section('image');
  imageSection.append(photoPicker('', item.image, value => { item.image = value; }));
  const story = section('story');
  story.append(translationTabs([localizedField('title', item.title, 120),
    localizedField('description', item.description, 1200, 4)]));

  const products = section('products');
  const catalogPicker = node('select');
  catalogPicker.add(new Option(copy.choose_catalog, ''));
  catalog.filter(product => product.visible).forEach(product =>
    catalogPicker.add(new Option(product.name[locale] || product.name.en, product.id)));
  const productActions = group('seasonal-actions');
  productActions.append(button(copy.add_product, () => {
    if (item.products.length < 60) { item.products.push(newProduct()); drawProducts(); }
  }), field(copy.choose_catalog, catalogPicker), button(copy.copy_product, () => {
    const product = catalog.find(entry => entry.id === catalogPicker.value);
    if (product && item.products.length < 60) {
      item.products.push({ ...structuredClone(product), id: id(), limit: 100 });
      drawProducts();
      refreshSummary();
    }
  }));
  products.append(productList, productActions);

  const schedule = section('schedule');
  const dates = group();
  const days = group('seasonal-fulfillment');
  const date = key => input(copy[key], item[key], value => { item[key] = value; }, { type: 'date' });
  dates.append(date('display_start'), date('display_end'));

  function drawDays() {
    days.replaceChildren(...item.fulfillment.map((value, index) => {
      const entry = group('seasonal-actions');
      entry.append(input(copy.fulfillment, value, day => { item.fulfillment[index] = day; }, { type: 'date' }),
        button(copy.remove, () => { item.fulfillment.splice(index, 1); drawDays(); }));
      return entry;
    }));
  }
  const orderHint = node('p', copy.same_dates);
  orderHint.hidden = !useDisplay;
  schedule.append(node('p', copy.schedule_help), orderHint, dates, days, button(copy.add_date, () => {
    if (item.fulfillment.length < 366) { item.fulfillment.push(''); drawDays(); }
  }));

  const placement = section('placement');
  placement.append(check(copy.promote, item.promote, value => { item.promote = value; }), node('p', copy.placement_help));
  const advanced = details(copy.advanced);
  advanced.classList.add('seasonal-advanced');
  const advancedError = node('p', '', 'seasonal-error');
  advancedError.hidden = true;
  advancedError.tabIndex = -1;
  advancedError.setAttribute('role', 'alert');
  advanced.append(advancedError);
  errors.set('advanced', advancedError);
  const ordering = group();
  ordering.hidden = useDisplay;
  ordering.append(date('order_start'), date('order_end'));
  advanced.append(check(copy.same_dates, useDisplay, value => { useDisplay = value; ordering.hidden = value; orderHint.hidden = !value; }), ordering,
    input(copy.priority, item.priority, value => { item.priority = Number(value); }, { type: 'number', min: -10000, max: 10000 }),
    check(copy.hero_visible, item.hero.visible, value => { item.hero.visible = value; }),
    check(copy.activate, item.enabled, value => { item.enabled = value; }));

  const photos = group();
  for (const [key, label] of [['image', 'hero_image'], ['mobile', 'mobile_image']]) {
    photos.append(photoPicker(copy[label], item.hero[key], value => { item.hero[key] = value; }, true));
  }
  advanced.append(photos);
  for (const key of ['focal', 'mobile_focal']) {
    const axes = node('fieldset', '', 'seasonal-field-grid');
    axes.append(node('legend', copy[key]));
    for (const [index, axis] of ['horizontal', 'vertical'].entries()) {
      axes.append(input(copy[axis], item.hero[key][index], value => { item.hero[key][index] = Number(value); },
        { type: 'number', min: 0, max: 100 }));
    }
    advanced.append(axes);
  }
  advanced.append(node('h3', copy.hero_copy), translationTabs([
    localizedField('hero_title', item.hero.headline, 140, 0, false),
    localizedField('hero_description', item.hero.description, 350, 3, false),
    localizedField('label', item.hero.label, 80, 0, false),
    localizedField('cta', item.hero.cta, 65, 0, false),
    localizedField('secondary', item.hero.secondary, 65, 0, false)
  ]));
  form.append(imageSection, story, products, schedule, placement, advanced);

  function error(key, message = copy['error_' + key]) {
    const target = errors.get(key) || summaryMessage;
    target.textContent = message || copy.error_save;
    target.hidden = false;
    if (target === errors.get('advanced')) advanced.open = true;
    target.focus();
  }
  function payload(action) {
    const config = structuredClone(item);
    config.fulfillment = config.fulfillment.filter(Boolean);
    const strict = action === 'publish' || (action === 'save' && item.state === 'published');
    if (strict && !config.image) return error('image');
    if (strict && locales.some(code => !config.title[code].trim() || !config.description[code].trim())) return error('story');
    for (const [index, product] of config.products.entries()) {
      for (const code of locales) {
        if (strict && !product.summary[code].trim()) product.summary[code] = product.description[code].trim().slice(0, 250);
      }
      for (let j = 0; j < product.variants.length; j++) {
        const variant = product.variants[j];
        const raw = priceText(item.products[index].variants[j]);
        const amount = minorUnits(raw);
        if ((!strict && !raw.trim()) || (amount > 0 && amount <= 1000000)) variant.price = amount ?? 0;
        else return error('products', copy.price_error);
      }
    }
    return new URLSearchParams({ configuration: JSON.stringify(config), intent: action,
      inherit_order_dates: useDisplay ? '1' : '0' });
  }
  async function submit(action) {
    for (const target of [...errors.values(), summaryMessage]) target.hidden = true;
    const body = payload(action);
    if (!body) return;
    if (action === 'preview') {
      const previewForm = node('form');
      previewForm.method = 'post';
      previewForm.target = '_blank';
      previewForm.action = route + '/preview?lang=' + locale;
      previewForm.hidden = true;
      for (const [key, value] of body) {
        const control = node('input');
        control.type = 'hidden';
        control.name = key;
        control.value = value;
        previewForm.append(control);
      }
      root.append(previewForm);
      previewForm.submit();
      previewForm.remove();
      return;
    }
    busy = true;
    updateButtons();
    try {
      const response = await fetch(route + '?lang=' + locale + '&editor=advanced', { method: 'POST', body });
      if (response.redirected && response.ok && new URL(response.url).pathname.startsWith('/admin/seasonal/')) {
        location.assign(response.url);
        return;
      }
      const data = await response.json().catch(() => ({}));
      error(data.field || 'save');
    } catch {
      error('save');
    } finally {
      busy = false;
      updateButtons();
    }
  }

  drawProducts();
  drawDays();
  refreshSummary();
  if (issue && Object.hasOwn(copy, 'error_' + issue)) error(issue);
})();
