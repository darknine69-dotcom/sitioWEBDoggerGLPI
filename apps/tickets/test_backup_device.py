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
