from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from .models import ElementoMiLista, ZonaObservador


@override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class UsuariosIndicadoresTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuarios = get_user_model().objects
        cls.admin = usuarios.create_user('admin@example.com', 'Admin', 'clave-segura', rol='admin')
        usuarios.create_user('punto1@example.com', 'Punto uno', 'clave-segura', rol='usuario')
        usuarios.create_user('punto2@example.com', 'Punto dos', 'clave-segura', rol='usuario')
        usuarios.create_user('observador@example.com', 'Observador', 'clave-segura', rol='observador')

    def setUp(self):
        self.client.force_login(self.admin)

    def test_pestana_observadores_muestra_solo_su_rol(self):
        respuesta = self.client.get(reverse('tickets:usuarios'), {'rol': 'observador'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['n_observadores'], 1)
        self.assertEqual([u.rol for u in respuesta.context['usuarios']], ['observador'])
        self.assertContains(respuesta, 'Observadores')

    def test_indicador_cuenta_puntos_sin_tickets_en_pagina_y_api(self):
        dashboard = self.client.get(reverse('tickets:dashboard'))
        datos = self.client.get(reverse('tickets:dashboard_data'))
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.context['n_puntos'], 2)
        self.assertEqual(datos.json()['kpis']['puntos'], 2)
        self.assertContains(dashboard, '?rol=usuario')

    def test_filtros_combinados_y_busqueda_glpi(self):
        usuarios = get_user_model().objects
        punto = usuarios.get(email='punto1@example.com')
        punto.glpi_user_id = 1234
        punto.ubicacion = 'Centro'
        punto.ultima_actividad = timezone.now()
        punto.save()
        observador = usuarios.get(email='observador@example.com')
        zona = ZonaObservador.objects.create(observador=observador, nombre='Norte')
        ElementoMiLista.objects.create(observador=observador, zona=zona, usuario=punto, tipo='usuario')
        respuesta = self.client.get(reverse('tickets:usuarios'), {'rol': 'usuario', 'q': '1234', 'zona': zona.pk, 'punto': 'Centro', 'glpi': 'con', 'en_linea': '1'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([u.pk for u in respuesta.context['usuarios']], [punto.pk])
