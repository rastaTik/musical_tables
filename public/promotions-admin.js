document.querySelector('#promotion-upload')?.addEventListener('click', async event => {
  const button = event.currentTarget;
  const file = document.querySelector('#promotion-file').files[0];
  const result = document.querySelector('#promotion-media');
  if (!file) { result.textContent = 'Choose a photograph.'; return; }
  button.disabled = true;
  try {
    const photo = await webPhoto(file);
    const response = await fetch('/admin/seasonal/upload', {
      method: 'POST', headers: { 'Content-Type': photo.type }, body: photo
    });
    const data = await response.json();
    result.textContent = response.ok ? data.filename : data.error;
    if (response.ok) document.querySelector('#promotion-photos')?.append(new Option(data.filename, data.filename));
  } catch {
    result.textContent = 'Upload failed. Try again.';
  } finally {
    button.disabled = false;
  }
});

const configField = document.querySelector('textarea[name="configuration"]');
if (configField) {
  const config = JSON.parse(configField.value);
  const form = configField.form;
  const editor = document.createElement('div');
  editor.className = 'promotion-editor';
  configField.closest('label').before(editor);
  configField.closest('label').hidden = true;
  const translated = () => ({ hy: '', en: '', ru: '' });
  const templates = {
    fulfillment: '',
    photos: '',
    variants: { id: 'standard', name: translated(), price: 0, serves: null, available: true },
    products: { id: '', name: translated(), summary: translated(), description: translated(), ingredients: translated(),
      allergens: translated(), photos: [], visible: true, available: true, limit: 25,
      variants: [{ id: 'standard', name: translated(), price: 0, serves: null, available: true }] }
  };
  const names = { hy: 'Հայերեն', en: 'English', ru: 'Русский', image: 'Desktop or campaign photograph',
    mobile: 'Mobile photograph', focal: 'Desktop focal point', mobile_focal: 'Mobile focal point',
    price: 'Unit price in USD cents', duration: 'Viewing duration in milliseconds', promote: 'Promote on homepage',
    divisions: 'Homepage divisions', announcement: 'Homepage announcement', cta: 'Button label' };
  const title = key => names[key] || String(key).replaceAll('_', ' ').replace(/^./, character => character.toUpperCase());
  function button(label, action) {
    const control = document.createElement('button');
    control.className = 'button outline';
    control.type = 'button';
    control.textContent = label;
    control.addEventListener('click', action);
    return control;
  }
  function draw() {
    editor.replaceChildren();
    Object.keys(config).forEach(key => editor.append(field(config, key, key)));
  }
  function field(parent, key, context) {
    const value = parent[key];
    const array = Array.isArray(value);
    if (value && typeof value === 'object') {
      const group = document.createElement('fieldset');
      const legend = document.createElement('legend');
      legend.textContent = typeof key === 'number' ? title(context) + ' ' + (key + 1) : title(key);
      group.append(legend);
      Object.keys(value).forEach(entry => {
        const name = array ? Number(entry) : entry;
        const row = document.createElement('div');
        row.append(field(value, name, key));
        if (array && Object.hasOwn(templates, key)) {
          const controls = document.createElement('div');
          controls.className = 'actions';
          if (name > 0) controls.append(button('Move up', () => {
            [value[name - 1], value[name]] = [value[name], value[name - 1]];
            draw();
          }));
          controls.append(button('Remove', () => { value.splice(name, 1); draw(); }));
          row.append(controls);
        }
        group.append(row);
      });
      if (array && Object.hasOwn(templates, key)) {
        group.append(button('Add ' + ({ fulfillment: 'fulfillment date', photos: 'photograph', products: 'product', variants: 'variant' })[key],
          () => { value.push(structuredClone(templates[key])); draw(); }));
      }
      return group;
    }

    const label = document.createElement('label');
    const text = typeof key === 'number' ? ({ fulfillment: 'Date', photos: 'Photo filename', focal: ['Horizontal %', 'Vertical %'][key],
      mobile_focal: ['Horizontal %', 'Vertical %'][key] })[context] || 'Value' : title(key);
    label.append(text);
    let control;
    if (key === 'state') {
      control = document.createElement('select');
      for (const state of ['draft', 'published', 'archived']) control.add(new Option(title(state), state));
    } else {
      control = document.createElement(['description', 'ingredients', 'allergens'].includes(context) ? 'textarea' : 'input');
      if (control.tagName === 'TEXTAREA') control.rows = 3;
      else if (typeof value === 'boolean') control.type = 'checkbox';
      else if (typeof value === 'number' || key === 'serves') control.type = 'number';
      else if (context === 'fulfillment' || /^(display|order)_(start|end)$/.test(key)) control.type = 'date';
      if (context === 'photos' || ['image', 'mobile'].includes(key)) control.setAttribute('list', 'promotion-photos');
    }
    control.value = value ?? '';
    if (control.type === 'checkbox') control.checked = value;
    control.addEventListener('input', () => {
      parent[key] = control.type === 'checkbox' ? control.checked :
        control.type === 'number' ? (control.value === '' ? null : Number(control.value)) : control.value;
    });
    label.append(control);
    return label;
  }
  const feedback = document.createElement('p');
  feedback.setAttribute('role', 'alert');
  feedback.className = 'form-error';
  form.append(feedback);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button[type=submit], .button.primary');
    button.disabled = true;
    feedback.textContent = '';
    configField.value = JSON.stringify(config);
    try {
      const response = await fetch(form.action, { method: 'POST', body: new URLSearchParams(new FormData(form)) });
      if (response.redirected) { location.assign(response.url); return; }
      feedback.textContent = (await response.json()).error || 'The configuration could not be saved.';
    } catch {
      feedback.textContent = 'The configuration could not be saved. Try again.';
    } finally {
      button.disabled = false;
    }
  });
  draw();
}

async function webPhoto(file) {
  if (!['image/jpeg', 'image/png'].includes(file.type) || file.size > 8388608) throw new Error('Invalid photograph');
  const image = await createImageBitmap(file);
  const scale = Math.min(1, 1920 / Math.max(image.width, image.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();
  return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('Image conversion failed')), 'image/jpeg', .88));
}
