(() => {
  const dialog = document.getElementById('pilot-dialog');
  if (!dialog || typeof dialog.showModal !== 'function') return;
  const form = document.getElementById('pilot-form');
  const start = document.getElementById('pilot-start');
  const heading = document.getElementById('pilot-heading');
  const intro = document.getElementById('pilot-description');
  const reminder = document.getElementById('pilot-reminder');
  const error = document.getElementById('pilot-error');
  const decision = document.getElementById('pilot-decision');
  const questions = document.getElementById('pilot-questions');
  const info = document.getElementById('pilot-choice-info');
  const recover = document.getElementById('pilot-recover');
  const submit = form.querySelector('button[type="submit"]');
  const key = 'dp-first-use-' + dialog.dataset.scope;
  const data = JSON.parse(document.getElementById('dashboard-data').textContent);
  const activity = JSON.stringify([data.onboarding_tour_completed, data.products?.length, data.recent_sales?.length]);
  let busy = false;

  function openForm() {
    start.hidden = true;
    form.hidden = false;
    heading.textContent = 'Tu experiencia';
    intro.textContent = 'Elige una respuesta para continuar. Tú decides si compartes tu experiencia con el equipo.';
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    heading.focus({ preventScroll: true });
  }

  function updateDecision() {
    questions.hidden = questions.disabled = decision.value !== 'submit';
    submit.textContent = questions.disabled ? 'Continuar' : 'Enviar mi opinión';
    info.textContent = decision.value === 'unused' ? 'Primero conoce la aplicación. Al terminar el recorrido podrás calificarla.' :
      decision.value === 'decline' ? 'Podrás seguir usando Datapyme. No guardaremos una evaluación ni volveremos a pedirte esta encuesta.' : '';
    info.hidden = !info.textContent;
    error.hidden = true;
  }

  async function save(action) {
    if (busy) return;
    if (!form.reportValidity()) return;
    if (action === 'unused') {
      try { sessionStorage.setItem(key, activity); } catch { /* La invitación reaparecerá al recargar. */ }
      form.reset();
      updateDecision();
      reminder.hidden = false;
      dialog.close();
      return;
    }
    const payload = {action};
    if (action === 'submit') {
      const data = new FormData(form);
      if (!data.get('reason').trim() && !data.get('change').trim()) {
        error.textContent = 'Responde al menos una de las dos preguntas abiertas.';
        error.hidden = false;
        form.elements.namedItem('reason').focus();
        return;
      }
      payload.consent = data.has('consent');
      data.delete('consent');
      payload.answers = Object.fromEntries(data);
    }
    busy = true;
    decision.disabled = true;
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
        if (response.status === 401 || response.status === 403) recover.hidden = false;
        throw new Error(response.status === 401 ? 'Tu sesión venció. Vuelve a iniciar sesión.' : detail);
      }
      form.reset();
      reminder.hidden = true;
      dialog.close();
      const message = response.status === 409 ? 'Ya registramos tu decisión.' :
        (action === 'submit' ? 'Gracias. Tu opinión quedó registrada.' : 'Tu decisión quedó registrada.');
      showToast(message, 'success');
    } catch (err) {
      error.textContent = err.name === 'Error' ? err.message : 'No pudimos confirmar el envío. Revisa tu conexión y vuelve a intentarlo.';
      error.hidden = false;
      error.scrollIntoView({block: 'nearest'});
    } finally {
      clearTimeout(timer);
      busy = false;
      decision.disabled = false;
      buttons.forEach(b => b.disabled = false);
    }
  }

  dialog.addEventListener('cancel', event => event.preventDefault());
  start.addEventListener('click', openForm);
  document.getElementById('pilot-return').addEventListener('click', openForm);
  recover.addEventListener('click', () => window.location.assign(ROOT_PATH + '/login'));
  decision.addEventListener('change', updateDecision);
  form.addEventListener('submit', event => { event.preventDefault(); save(decision.value); });
  let firstUse = false;
  try { firstUse = sessionStorage.getItem(key) === activity; } catch { /* Mostrar invitación. */ }
  if (firstUse) reminder.hidden = false;
  else dialog.showModal();
})();
