self.addEventListener('push', event => {
  let aviso = null;
  try { aviso = event.data.json().aviso; } catch (_) {}
  const url = Number.isSafeInteger(aviso) && aviso > 0
    ? new URL('push/abrir/' + aviso + '/', self.registration.scope).href
    : self.registration.scope;
  event.waitUntil(self.registration.showNotification('Dogger · Mesa de Ayuda TI', {
    body: 'Tienes novedades. Abre Dogger para revisarlas.',
    data: {url}, tag: 'dogger-avisos', renotify: true
  }));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const url = new URL(event.notification.data?.url || self.registration.scope);
    if (url.origin !== self.location.origin) return;
    const tabs = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    const tab = tabs.find(item => item.url === url.href);
    return tab ? tab.focus() : self.clients.openWindow(url.href);
  })());
});
