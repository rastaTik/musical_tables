for (const toggle of document.querySelectorAll('[data-password-toggle]')) {
  const field = document.getElementById(toggle.getAttribute('aria-controls'));
  toggle.hidden = false;
  toggle.addEventListener('click', () => {
    const shown = field.type === 'password';
    field.type = shown ? 'text' : 'password';
    toggle.textContent = shown ? toggle.dataset.hide : toggle.dataset.show;
    toggle.setAttribute('aria-pressed', String(shown));
  });
}

for (const form of document.querySelectorAll('[data-auth-form]')) {
  const button = form.querySelector('[data-waiting]');
  const label = button.textContent;
  form.addEventListener('submit', () => {
    button.disabled = true;
    button.textContent = button.dataset.waiting;
    form.setAttribute('aria-busy', 'true');
  });
  window.addEventListener('pageshow', () => {
    form.removeAttribute('aria-busy');
    button.disabled = false;
    button.textContent = label;
  });
}
