from io import BytesIO
from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from apps.tickets.models import ConfigSitio

class RedesAdicionalesTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(email='admin@ejemplo.com', password='clave', nombre='Admin', rol='admin')
        self.user = get_user_model().objects.create_user(email='user@ejemplo.com', password='clave', nombre='Usuario', rol='usuario')
        self.url = reverse('accounts:configuracion_pagina')

    def imagen(self):
        output = BytesIO()
        Image.new('RGB', (8, 8), 'red').save(output, format='PNG')
        return SimpleUploadedFile('icono.png', output.getvalue(), content_type='image/png')

    def test_agregar_y_eliminar_red(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {'red_adicional':'agregar', 'red_nombre':'YouTube', 'red_url':'https://youtube.com/', 'red_icono':self.imagen()})
        self.assertEqual(response.status_code, 302)
        red = ConfigSitio.cargar().redes_adicionales[0]
        self.assertEqual(red['nombre'], 'YouTube')
        self.assertTrue(red['icono'].startswith('iVBOR'))
        self.client.post(self.url, {'red_adicional':'activar', 'red_id':red['id']})
        self.assertFalse(ConfigSitio.cargar().redes_adicionales[0]['activo'])
        self.client.post(self.url, {'red_adicional':'activar', 'red_id':red['id'], 'activo':'1'})
        self.assertTrue(ConfigSitio.cargar().redes_adicionales[0]['activo'])
        self.client.post(self.url, {'red_adicional':'eliminar', 'red_id':red['id']})
        self.assertEqual(ConfigSitio.cargar().redes_adicionales, [])

    def test_rechaza_url_y_archivo_invalidos_y_usuario_no_admin(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, {'red_adicional':'agregar', 'red_nombre':'Prueba', 'red_url':'javascript:alert(1)', 'red_icono':self.imagen()})
        self.client.post(self.url, {'red_adicional':'agregar', 'red_nombre':'Prueba', 'red_url':'https://example.com/', 'red_icono':SimpleUploadedFile('malo.png', b'no es imagen')})
        self.assertEqual(ConfigSitio.cargar().redes_adicionales, [])
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url, {'red_adicional':'agregar'}).status_code, 404)
