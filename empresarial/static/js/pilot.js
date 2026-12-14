(() => {
  const dialog = document.getElementById('pilot-dialog');
  if (!dialog || typeof dialog.showModal !== 'function') return;
  const form = document.getElementById('pilot-form');
  const start = document.getElementById('pilot-start');
  const heading = document.getElementById('pilot-heading');
  const intro = document.getElementById('pilot-description');
  const reminder = document.getElementById('pilot-reminder');
  const error = document.getElementById('pilot-error');
  const key = 'dp-pilot-' + dialog.dataset.scope;
  let busy = false;

  function openForm() {
    start.hidden = true;
    form.hidden = false;
    heading.textContent = 'Tu experiencia';
    intro.textContent = 'Piensa en la última tarea que intentaste. Si aún no has usado la aplicación, puedes probarla y volver después.';
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    heading.focus({ preventScroll: true });
  }

  function later() {
    if (busy) return;
    try { sessionStorage.setItem(key, 'later'); } catch { /* El navegador puede bloquear el almacenamiento. */ }
    error.hidden = true;
    reminder.hidden = false;
    dialog.close();
  }

  async function save(action) {
    if (busy) return;
    const payload = {action};
    if (action === 'submit') {
      if (!form.reportValidity()) return;
      const data = new FormData(form);
      payload.consent = data.has('consent');
      data.delete('consent');
      payload.answers = Object.fromEntries(data);
    }
    busy = true;
    error.hidden = true;
    const buttons = form.querySelectorAll('button');
    buttons.forEach(b => b.disabled = true);
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), 15000);
    try {
      const response = await fetch(ROOT_PATH + '/api/pilot/feedback', {
        method: 'POST', headers: getAuthHeaders({'Content-Type':'application/json', 'Accept':'application/json'}),
        body: JSON.stringify(payload), signal: abort.signal, redirect: 'error'
      });
      const result = await response.json();
      if (response.status !== 409 && !(response.status === 201 && result.status === 'saved')) {
        const detail = typeof result.detail === 'string' ? result.detail : 'Revisa las opciones y vuelve a intentar.';
        throw new Error(response.status === 401 ? 'Tu sesión venció. Vuelve a iniciar sesión.' : detail);
      }
      form.reset();
      reminder.hidden = true;
      dialog.close();
      const message = response.status === 409 ? 'Ya registramos tu decisión.' :
        (action === 'submit' ? 'Gracias. Tu opinión quedó registrada.' : 'Tu decisión quedó registrada.');
      showToast(message, 'success');
    } catch (err) {
      error.textContent = err.name === 'Error' ? err.message : 'No pudimos confirmar el envío. Reintenta o vuelve a Datapyme.';
      error.hidden = false;
      error.scrollIntoView({block: 'nearest'});
    } finally {
      clearTimeout(timer);
      busy = false;
      buttons.forEach(b => b.disabled = false);
    }
  }

  dialog.addEventListener('cancel', event => event.preventDefault());
  start.addEventListener('click', openForm);
  document.getElementById('pilot-return').addEventListener('click', openForm);
  form.addEventListener('submit', event => { event.preventDefault(); save('submit'); });
  form.querySelectorAll('[data-action]').forEach(btn => {
    btn.addEventListener('click', () => btn.dataset.action === 'later' ? later() : save('decline'));
  });
  let deferred = false;
  try { deferred = sessionStorage.getItem(key) === 'later'; } catch { /* Mostrar invitación. */ }
  if (deferred) reminder.hidden = false;
  else dialog.showModal();
})();
