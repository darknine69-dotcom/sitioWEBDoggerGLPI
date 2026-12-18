(() => {
  const box = document.getElementById('doggerPush');
  if (!box) return;
  const button = box.querySelector('button');
  const status = box.querySelector('[role="status"]');
  if (!window.isSecureContext || !navigator.serviceWorker || !window.PushManager || !window.Notification) {
    status.textContent = 'Se requiere HTTPS y un navegador con Web Push. En Android prueba con Chrome.';
    return;
  }

  let registration, subscription, key, active;
  async function api(accion) {
    const response = await fetch(box.dataset.url, {
      method: 'POST', mode: 'same-origin', redirect: 'error',
      headers: {'Content-Type': 'application/json',
        'X-CSRFToken': document.querySelector('meta[name="csrfmiddlewaretoken"]').content},
      body: JSON.stringify({accion, datos: subscription})
    });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }
  function render() {
    button.textContent = active ? 'Desactivar' : 'Activar';
    button.disabled = !active && (!key || Notification.permission === 'denied');
    status.textContent = active ? 'Activadas para esta cuenta en este navegador. Desactívalas en equipos compartidos.'
      : !key ? 'El servidor aún no tiene configurado el envío push.'
      : Notification.permission === 'denied' ? 'Permite las notificaciones en los ajustes del sitio y recarga.'
      : 'Recibe los avisos de la campana incluso con la página cerrada.';
  }
  async function init() {
    registration = await navigator.serviceWorker.getRegistration(box.dataset.worker);
    if (registration && registration.scope !== new URL('.', new URL(box.dataset.worker, location.href)).href) {
      registration = null;
    }
    subscription = registration ? await registration.pushManager.getSubscription() : null;
    const state = await api('estado');
    active = state.activo;
    key = state.clave;
    render();
  }
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      if (active) {
        await api('baja');
        active = false;
        await subscription.unsubscribe();
        subscription = null;
      } else {
        if (await Notification.requestPermission() !== 'granted') return render();
        registration = await navigator.serviceWorker.register(box.dataset.worker);
        if (!registration.active) {
          const worker = registration.installing || registration.waiting;
          await new Promise((resolve, reject) => {
            const timer = setTimeout(reject, 15000);
            const check = () => {
              if (worker.state === 'activated') { clearTimeout(timer); resolve(); }
            };
            worker.addEventListener('statechange', check);
            check();
          });
        }
        // Si el navegador cambió de cuenta o clave, no reutilizar la suscripción anterior.
        if (subscription) await subscription.unsubscribe();
        const bytes = atob(key.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(key.length / 4) * 4, '='));
        subscription = await registration.pushManager.subscribe({
          userVisibleOnly: true, applicationServerKey: Uint8Array.from(bytes, c => c.charCodeAt(0))
        });
        active = (await api('alta')).activo;
      }
      render();
    } catch (error) {
      render();
      status.textContent = error?.message === '429' ? 'Límite de dispositivos alcanzado.'
        : 'No se pudo confirmar el cambio. Revisa permisos y conexión y vuelve a intentarlo.';
    }
  });
  init().catch(() => { status.textContent = 'No se pudo consultar el servicio push. Recarga la página.'; });
})();
