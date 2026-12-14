const calendarForm = document.querySelector('[data-calendar-form]');
calendarForm.addEventListener('submit', event => {
  const selected = [...document.querySelectorAll('[data-calendar-date]:checked')].map(input => input.value);
  const operation = event.submitter?.value;
  calendarForm.elements.selected.value = selected.join(',');
  if (selected.length && !calendarForm.elements.end.value) calendarForm.elements.date.value = selected[0];
  if ((operation === 'block' || operation === 'reopen') && !window.confirm(calendarForm.dataset.confirm)) {
    event.preventDefault();
  }
});
