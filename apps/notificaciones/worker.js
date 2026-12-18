self.addEventListener('push', event => {
  event.waitUntil(self.registration.showNotification('Dogger · Mesa de Ayuda TI', {
    body: 'Tienes novedades. Abre Dogger para revisarlas.',
    tag: 'dogger-avisos',
    renotify: true
  }));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const url = self.registration.scope;
    const tabs = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    const tab = tabs.find(item => item.url === url);
    return tab ? tab.focus() : self.clients.openWindow(url);
  })());
});
