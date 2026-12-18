"""Ensayos de descarga en bases y directorios de prueba."""
import hashlib
import io
import os
from pathlib import Path
from unittest.mock import patch

import zipfile
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from . import test_agente_windows as fixtures
from .backup_device import archive
from .models import RegistroBackup, TrabajoBackup


class Device(fixtures.TransactionTestCase):
    setUp = fixtures.External.setUp
    tls = fixtures.External.tls

    def login(self):
        self.admin = get_user_model().objects.create_user('prueba@example.com','Prueba','login-test',rol='admin')
        self.client.force_login(self.admin)
        self.url_create = reverse('tickets:crear_backup')
        self.page = reverse('tickets:backups')
        self.payload = dict(tipo='media', destino='dispositivo', password='login-test',
                            acepto_zip_local='1', transferencia=self.client.get(self.page,secure=True).context['transferencia'])

    def test_security(self):
        self.login()
        other = Client()
        other.force_login(self.admin)
        for client in (other, self.client):
            response = client.post(self.url_create,self.payload,secure=client is other)
            self.assertIn(response.status_code,(302,403))
            self.assertFalse(response.streaming)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.admin)
        self.assertEqual(csrf.post(self.url_create,self.payload,secure=True).status_code,403)
        self.assertEqual(other.post(self.url_create,dict(self.payload,consulta='1'),secure=True).status_code,403)
        bad = dict(self.payload,acepto_zip_local='')
        self.assertEqual(self.client.post(self.url_create,bad,secure=True).status_code,302)
        self.assertFalse(TrabajoBackup.objects.exists())
        self.assertFalse(RegistroBackup.objects.filter(accion='web_preparando').exists())

    def test_download(self):
        self.login()
        (self.media/'config.json').write_text('NO')
        with patch('tempfile.TemporaryFile',side_effect=AssertionError), patch('tempfile.NamedTemporaryFile',side_effect=AssertionError):
            response = self.client.post(self.url_create,self.payload,secure=True)
            self.assertTrue(response.streaming)
            self.assertIn('attachment',response['Content-Disposition'])
            body = b''.join(response.streaming_content)
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            self.assertEqual(z.namelist(),['media/test.jpg'])
            self.assertFalse(z.getinfo('media/test.jpg').flag_bits & 1)
            self.assertEqual(z.read('media/test.jpg'),(self.media/'test.jpg').read_bytes())
        self.assertFalse(self.client.post(self.url_create,self.payload,secure=True).streaming)
        data = self.client.post(self.url_create,dict(self.payload,consulta='1'),secure=True).json()
        self.assertEqual(data['estado'],'enviada')
        self.assertEqual(data['sha256'],hashlib.sha256(body).hexdigest())
        self.assertFalse(TrabajoBackup.objects.exists())

    def test_cancel(self):
        self.login()
        response = self.client.post(self.url_create,self.payload,secure=True)
        next(iter(response.streaming_content))
        response.close()
        self.assertEqual(RegistroBackup.objects.latest('pk').accion,'web_interrumpida')
        self.assertFalse(TrabajoBackup.objects.exists())

    def test_limits(self):
        with patch('apps.tickets.backup_device.MAX_BYTES',1024),self.assertRaises(ValueError):
            b''.join(archive('media'))

    def test_browser(self):
        if not os.getenv('DOGGER_BROWSER_TEST'):
            self.skipTest('Prueba opcional de navegador')
        from playwright.sync_api import sync_playwright
        self.login()
        server = self.tls()
        origin = f'https://localhost:{server.url.port}'
        pages = []
        for i in range(3):
            c = Client()
            c.force_login(self.admin)
            pages.append(c.cookies['sessionid'].value)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for i,session in enumerate(pages):
                ctx = browser.new_context(ignore_https_errors=True,accept_downloads=True,
                    viewport=dict(width=390 if i==2 else 1280,height=800),has_touch=i==2,is_mobile=i==2)
                ctx.add_cookies([dict(name='sessionid',value=session,url=origin)])
                page = ctx.new_page()
                if i == 0:
                    page.add_init_script("""window.showSaveFilePicker = async ({suggestedName}) => {
                        const root = await navigator.storage.getDirectory();
                        return window.testHandle = await root.getFileHandle(suggestedName, {create:true});
                    }""")
                elif i == 2:
                    page.add_init_script("window.showSaveFilePicker = undefined")
                page.set_default_timeout(12000)
                page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/panel/backups/') else r.abort())
                page.goto(origin+self.page)
                page.keyboard.press('Escape')
                page.click('[data-open-dialog=bkCreate]')
                form=page.locator('#bkCreate form')
                radio=form.locator('[value=dispositivo]')
                if i==2:
                    radio.tap()
                else:
                    radio.click()
                form.locator('[name=tipo]').select_option('media')
                self.assertEqual(form.locator('[name=clave_zip]').count(),0)
                form.locator('[name=acepto_zip_local]').check()
                form.locator('[name=password]').fill(self.payload['password'])
                if i == 0:
                    form.locator('.btn-primary').click()
                    page.locator('#bkDownload[data-ok]').wait_for()
                    self.assertEqual(page.locator('#bkDownload progress').evaluate('p=>p.value'),100)
                    self.assertTrue(page.evaluate('async () => (await window.testHandle.getFile()).size > 0'))
                    ctx.close()
                    continue
                if form.locator('#bkPick').is_visible():
                    form.locator('#bkPick').uncheck()
                with page.expect_download() as event:
                    form.locator('.btn-primary').click()
                path=self.root/('browser%d.zip'%i)
                event.value.save_as(path)
                page.locator('#bkDownload label').wait_for()
                page.locator('#bkDownload input').set_input_files(str(path))
                page.locator('#bkDownload span').filter(has_text='finalizada y verificada').wait_for()
                with zipfile.ZipFile(path) as z:
                    self.assertEqual(z.read('media/test.jpg'),(self.media/'test.jpg').read_bytes())
                ctx.close()
            browser.close()
        self.assertFalse(TrabajoBackup.objects.exists())

    def control(self, action='', client=None, payload=None, **extra):
        return (client or self.client).post(self.url_create, dict(destino='dispositivo', consulta='1',
            transferencia=(payload or self.payload)['transferencia'], accion_web=action, **extra), secure=True)

    def test_cancel_stalled_passenger_and_retry(self):
        self.login()
        old = self.client.post(self.url_create, self.payload, secure=True)
        self.addCleanup(old.close)
        stream = iter(old.streaming_content)
        next(stream)
        page = self.client.get(self.page, secure=True)
        self.assertContains(page, 'Cancelar descarga')
        recovered = dict(self.payload, transferencia=page.context['descarga_actual'])
        self.assertEqual(self.control('cancelar', payload=recovered).json()['estado'], 'cancelando')
        self.assertEqual(self.control('cancelar').json()['estado'], 'cancelando')
        self.assertEqual(RegistroBackup.objects.filter(accion='web_cancelando').count(), 1)
        # No se vuelve a iterar la respuesta: el vigilante debe cerrar la fuente.
        import time
        for _ in range(80):
            if RegistroBackup.objects.filter(accion='web_cancelada').exists():
                break
            time.sleep(.1)
        status = self.control().json()
        self.assertEqual(status['estado'], 'cancelada')
        fresh = dict(self.payload, transferencia=status['siguiente'])
        retry = self.client.post(self.url_create, fresh, secure=True)
        self.addCleanup(retry.close)
        self.assertTrue(retry.streaming)
        self.assertEqual(list(stream), [])
        old.close()
        self.assertEqual(self.control(payload=fresh).json()['estado'], 'descargando')
        self.assertEqual(self.control('cancelar').json()['estado'], 'cancelada')
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(b''.join(retry.streaming_content))))
        self.assertEqual(self.control(payload=fresh).json()['estado'], 'enviada')

    def test_two_tabs_and_devices(self):
        self.login()
        other = Client()
        other.force_login(self.admin)
        second = dict(self.payload, transferencia=self.client.get(self.page,secure=True).context['transferencia'])
        response = self.client.post(self.url_create,self.payload,secure=True)
        self.addCleanup(response.close)
        self.assertEqual(other.get(self.page,secure=True).context['descarga_actual'], 'ocupada')
        self.assertEqual(self.control('cancelar', client=other).status_code, 403)
        for payload in (second, self.payload):
            self.assertFalse(self.client.post(self.url_create,payload,secure=True).streaming)
        self.assertEqual(self.control('revisar', payload=second).json()['estado'],'ocupada')
        self.assertEqual(self.control('cancelar', payload=second).json()['estado'],'cancelada')
        self.assertEqual(self.control().json()['estado'],'descargando')
        self.assertFalse(self.client.post(self.url_create,second,secure=True).streaming)
        self.control('cancelar')
        self.assertEqual(list(response.streaming_content), [])
        self.assertEqual(self.control().json()['estado'],'cancelada')

    def test_abandoned_and_legacy(self):
        from datetime import timedelta
        from django.utils import timezone
        self.login()
        def stale(detail, age):
            RegistroBackup.objects.create(actor=self.admin, archivo='web_' + os.urandom(16).hex()+'.zip',
                fecha=timezone.now()-timedelta(seconds=age), accion='web_preparando',detalle=detail)
        stale('media:binding', 5)
        self.assertEqual(self.control('revisar').json()['estado'], 'libre')
        stale('media', 5)
        self.assertEqual(self.control('revisar').json()['estado'], 'ocupada')
        RegistroBackup.objects.filter(detalle='media').update(fecha=timezone.now()-timedelta(hours=1))
        self.assertEqual(self.control('revisar').json()['estado'], 'libre')
        self.assertEqual(RegistroBackup.objects.filter(accion='web_interrumpida').count(), 2)
        self.assertEqual(RegistroBackup.objects.filter(accion='web_preparando').count(), 2)

    def test_verified_and_wrong_file(self):
        self.login()
        response = self.client.post(self.url_create,self.payload,secure=True)
        data = b''.join(response.streaming_content)
        self.assertEqual(self.control('verificar', cadena='0'*64).status_code,409)
        self.assertEqual(self.control('cancelar').json()['estado'],'enviada')
        for _ in range(2):
            self.assertEqual(self.control('verificar',cadena=hashlib.sha256(data).hexdigest()).json()['estado'],'verificada')
        self.assertEqual(RegistroBackup.objects.filter(accion='web_verificada').count(),1)

    def test_stalled_socket_expiry(self):
        import time
        self.login()
        with patch('apps.tickets.backup_device.WATCH', .1), patch('apps.tickets.backup_device.IDLE', .3):
            response = self.client.post(self.url_create,self.payload,secure=True)
            self.addCleanup(response.close)
            for _ in range(40):
                if RegistroBackup.objects.filter(accion='web_interrumpida').exists():
                    break
                time.sleep(.1)
            self.assertEqual(self.control().json()['estado'],'interrumpida')
            self.assertEqual(list(response.streaming_content), [])


    def test_browser_offline_and_cancel(self):
        if not os.getenv('DOGGER_BROWSER_TEST'):
            self.skipTest('Prueba opcional de navegador')
        from playwright.sync_api import sync_playwright
        self.login()
        server = self.tls()
        origin = f'https://localhost:{server.url.port}'
        response = self.client.post(self.url_create, self.payload, secure=True)
        self.addCleanup(response.close)
        stream = iter(response.streaming_content)
        next(stream)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(ignore_https_errors=True)
            ctx.add_cookies([dict(name='sessionid', value=self.client.cookies['sessionid'].value, url=origin)])
            page = ctx.new_page()
            page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/panel/backups/') else r.abort())
            page.goto(origin+self.page)
            page.keyboard.press('Escape')
            page.locator('#bkDownload span').filter(has_text='Descargando').wait_for(timeout=12000)
            ctx.set_offline(True)
            page.click('#bkCancel', timeout=8000)
            page.locator('#bkDownload span').filter(has_text='sin confirmar').wait_for(timeout=10000)
            ctx.set_offline(False)
            page.locator('#bkDownload span').filter(has_text='Descarga cancelada').wait_for(timeout=18000)
            self.assertTrue(page.locator('#bkCancel').is_hidden())
            browser.close()
        self.assertEqual(list(stream), [])
        self.assertEqual(self.control().json()['estado'], 'cancelada')

    def test_parallel_workers_exclusive_guard(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from .backup_device import guard
        self.login()
        barrier = Barrier(2)
        def contender():
            barrier.wait(5)
            handle = guard(self.admin)
            try:
                barrier.wait(5)
                return handle is not None
            finally:
                if handle:
                    handle.close()
        with ThreadPoolExecutor(2) as workers:
            self.assertEqual(sorted(workers.map(lambda _: contender(), range(2))), [False, True])
        with guard(self.admin) as handle:
            self.assertFalse(handle.closed)

    def test_cancel_blocked_exporter(self):
        from unittest.mock import Mock
        from .backup_device import Transfer, guard, record
        self.login()
        filename = 'web_' + '1'*32 + '.zip'
        record(self.admin, filename, 'descargando')
        body = Transfer(self.admin, filename, 'db', guard(self.admin))
        self.addCleanup(body.close)
        body.proc = Mock()
        body.proc.poll.return_value = None
        record(self.admin, filename, 'cancelando')
        with patch('apps.tickets.backup_device.WATCH', .01):
            from threading import Thread
            watcher = Thread(target=body.watch, daemon=True)
            watcher.start()
            watcher.join(5)
            self.assertFalse(watcher.is_alive())
        body.proc.kill.assert_called_once()
        self.assertTrue(body.handle.closed)
        self.assertEqual(RegistroBackup.objects.latest('pk').accion, 'web_cancelada')

    def test_history_progress_browser(self):
        if not os.getenv('DOGGER_BROWSER_TEST'):
            self.skipTest('Prueba opcional de navegador')
        from playwright.sync_api import sync_playwright
        self.login()
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections
        job = TrabajoBackup.objects.create(tipo='media', nombre='Prueba')
        worker = self.enterContext(ThreadPoolExecutor(1))

        def advance(state):
            try:
                TrabajoBackup.objects.filter(pk=job.pk).update(estado=state, archivo='dogger_media_prueba.zip')
            finally:
                connections.close_all()

        server = self.tls()
        origin = f'https://localhost:{server.url.port}'
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(ignore_https_errors=True)
            ctx.add_cookies([dict(name='sessionid', value=self.client.cookies['sessionid'].value, url=origin)])
            page = ctx.new_page()
            page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/panel/backups/') else r.abort())
            page.goto(origin+self.page)
            page.keyboard.press('Escape')
            page.set_default_timeout(14000)
            page.locator('#bkHistory progress[value="0"]').wait_for()
            page.locator('[data-bk-action="cancelar"]').click()
            self.assertIn('Prueba',page.locator('#bkActionText').inner_text())
            self.assertIn('Cancelados',page.locator('#bkActionText').inner_text())
            page.get_by_role('button',name='Mantener en cola').click()
            for state in ('ejecutando', 'verificando', 'completado'):
                worker.submit(advance, state).result()
                row = page.locator('#bkHistory tr[data-state="'+state+'"]')
                row.wait_for()
                self.assertEqual(row.locator('progress').get_attribute('value'), '100' if state=='completado' else None)
            row.locator('[data-bk-action="descargar"]').click()
            page.locator('#bkAction[open]').wait_for()
            browser.close()

    def test_cancel_pending_jobs(self):
        self.login()
        for destination, operation in [('windows','generar'), ('hosting','generar'), ('hosting','verificar')]:
            job = TrabajoBackup.objects.create(tipo='media', destino=destination, operacion=operation)
            url = reverse('tickets:accion_backup',args=[job.pk])
            data = dict(accion='cancelar',password='login-test')
            self.assertContains(self.client.get(self.page,secure=True),'data-bk-action="cancelar"')
            for _ in range(2):
                self.assertEqual(self.client.post(url,data,secure=True).status_code,302)
            job.refresh_from_db()
            self.assertEqual(job.estado,'cancelado')
            self.assertIsNotNone(job.finalizado)
        main = self.client.get(self.page, secure=True)
        self.assertNotContains(main, 'data-state="cancelado"')
        self.assertContains(main, 'id="bkCancelled">3</strong>')
        self.assertEqual(RegistroBackup.objects.filter(accion='cancelacion').count(),3)
        self.assertContains(self.client.get(self.page,{'estado':'cancelado'},secure=True),'data-state="cancelado"',count=3)
        for state in ('ejecutando','verificando','completado'):
            TrabajoBackup.objects.filter(pk=job.pk).update(estado=state)
            self.client.post(url,data,secure=True)
            job.refresh_from_db()
            self.assertEqual(job.estado,state)

    def test_local_device_transport(self):
        self.login()
        local = dict(HTTP_HOST='127.0.0.1:8000', SERVER_SOFTWARE='WSGIServer/0.2', REMOTE_ADDR='127.0.0.1')
        with self.settings(DEBUG=True, ALLOWED_HOSTS=['127.0.0.1', 'localhost', 'testserver']):
            page = self.client.get(self.page, **local)
            ticket = page.context['transferencia']
            self.assertTrue(ticket)
            payload = dict(self.payload, transferencia=ticket)
            for change in [dict(REMOTE_ADDR='192.168.1.5'), dict(HTTP_HOST='testserver'),
                           dict(SERVER_SOFTWARE='Passenger'), dict(HTTP_X_FORWARDED_FOR='127.0.0.1')]:
                req = {**local, **change}
                self.assertFalse(self.client.get(self.page, **req).context['transferencia'])
                self.assertEqual(self.client.post(self.url_create, payload, **req).status_code, 403)
            response = self.client.post(self.url_create, payload, **local)
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(b''.join(response.streaming_content))))
        with self.settings(DEBUG=False, ALLOWED_HOSTS=['127.0.0.1','testserver']):
            self.assertFalse(self.client.get(self.page, **local).context['transferencia'])
            self.assertFalse(self.client.get(self.page, HTTP_HTTPS='on').context['transferencia'])
            ticket = self.client.get(self.page, HTTPS='on').context['transferencia']
            self.assertTrue(ticket)
            response = self.client.post(self.url_create, dict(self.payload,transferencia=ticket), HTTPS='on')
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(b''.join(response.streaming_content))))

    def test_logical_device(self):
        import json
        self.login()
        with patch('apps.tickets.backup_device.logical_database', return_value=True):
            for kind in ('db','full'):
                page = self.client.get(self.page,secure=True)
                self.assertContains(page, 'acepto_logico')
                payload = dict(self.payload,tipo=kind,transferencia=page.context['transferencia'])
                self.assertFalse(self.client.post(self.url_create,payload,secure=True).streaming)
                response = self.client.post(self.url_create,dict(payload,acepto_logico='1'),secure=True)
                self.assertTrue(response.streaming)
                with zipfile.ZipFile(io.BytesIO(b''.join(response.streaming_content))) as z:
                    self.assertIsNone(z.testzip())
                    rows = json.loads(z.read('database/django-fixtures.json'))
                    self.assertIn('accounts.usuario', {r['model'] for r in rows})
                    self.assertNotIn('sessions.session', {r['model'] for r in rows})
                    if kind == 'full':
                        self.assertEqual(z.read('media/test.jpg'),(self.media/'test.jpg').read_bytes())
                        self.assertIn('source/manage.py',z.namelist())
