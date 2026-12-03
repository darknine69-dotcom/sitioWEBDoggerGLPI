"""Regresiones de los contadores compartidos entre vistas."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse

from apps.tickets.context_processors import _total_sin_revisar_en_request, dogger_config


class RendimientoContadoresTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuario = get_user_model()
        cls.admin = usuario.objects.create_user("perf-admin@example.test", "Admin", "x", rol="admin")
        cls.tecnico = usuario.objects.create_user("perf-tecnico@example.test", "Técnico", "x", rol="tecnico")
        cls.usuario = usuario.objects.create_user("perf-usuario@example.test", "Usuario", "x", rol="usuario")

    def _request(self, usuario, nombre="dashboard"):
        url = reverse("tickets:" + nombre)
        request = RequestFactory().get(url)
        request.user = usuario
        request.resolver_match = resolve(url)
        return request

    def test_consultas_y_contadores_para_staff(self):
        for usuario in (self.admin, self.tecnico):
            with self.subTest(rol=usuario.rol):
                request = self._request(usuario)
                with CaptureQueriesContext(connection) as queries:
                    contexto = dogger_config(request)
                repetidas = [q for q in queries if "rec:sin-asignar" in q["sql"]]
                print("MEDICION_CONTADORES", usuario.rol, "consultas", len(queries), "sin_asignar", len(repetidas))
                self.assertEqual(len(repetidas), 1)
                self.assertEqual(contexto["sin_asignar_total"], contexto["menu_mios"])

    def test_bandeja_sin_asignar_conserva_contexto_de_vista(self):
        with patch("apps.tickets.context_processors._sin_revisar_sin_asignar", return_value=3):
            contexto = dogger_config(self._request(self.admin, "sin_asignar"))
        self.assertNotIn("sin_asignar_total", contexto)
        self.assertEqual(contexto["menu_mios"], 3)

    def test_conteo_no_se_comparte_entre_peticiones(self):
        with patch("apps.tickets.context_processors._sin_revisar_sin_asignar", side_effect=[2, 5]) as consulta:
            primera = dogger_config(self._request(self.admin))
            segunda = dogger_config(self._request(self.admin))
        self.assertEqual((primera["menu_mios"], primera["sin_asignar_total"]), (2, 2))
        self.assertEqual((segunda["menu_mios"], segunda["sin_asignar_total"]), (5, 5))
        self.assertEqual(consulta.call_count, 2)

    def test_consultas_usuario(self):
        with CaptureQueriesContext(connection) as queries:
            contexto = dogger_config(self._request(self.usuario))
        repetidas = [q for q in queries if "rec:sin-asignar" in q["sql"]]
        print("MEDICION_CONTADORES usuario consultas", len(queries), "sin_asignar", len(repetidas))
        self.assertEqual(len(repetidas), 0)
        self.assertEqual(contexto["menu_mios"], contexto["menu_total"])

    def test_total_se_reutiliza_solo_para_usuario_y_rol_de_la_peticion(self):
        primera = self._request(self.usuario)
        segunda = self._request(self.usuario)
        with patch("apps.notificaciones.services.sin_revisar", side_effect=[2, 5, 7]) as consulta:
            self.assertEqual(_total_sin_revisar_en_request(primera, self.usuario), 2)
            self.assertEqual(_total_sin_revisar_en_request(primera, self.usuario), 2)
            self.assertEqual(_total_sin_revisar_en_request(segunda, self.usuario), 5)
            self.assertEqual(_total_sin_revisar_en_request(primera, self.admin), 7)
        self.assertEqual(consulta.call_count, 3)

    def test_menu_observador_cuenta_solo_su_lista(self):
        from apps.tickets.models import ElementoMiLista

        usuario = get_user_model()
        observador = usuario.objects.create_user("obs-perf@example.test", "Obs", "x", rol="observador")
        otro = usuario.objects.create_user("otro-obs@example.test", "Otro", "x", rol="observador")
        ElementoMiLista.objects.create(observador=observador, tipo=ElementoMiLista.TIPO_USUARIO, usuario=self.usuario, usuario_email=self.usuario.email)
        ElementoMiLista.objects.create(observador=otro, tipo=ElementoMiLista.TIPO_USUARIO, usuario=self.usuario, usuario_email=self.usuario.email)
        request = RequestFactory().get(reverse("tickets:obs_panel"))
        request.user = observador
        request.resolver_match = resolve(request.path)
        self.assertEqual(dogger_config(request)["menu_mios"], 1)
