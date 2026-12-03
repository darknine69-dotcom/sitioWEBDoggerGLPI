"""Medición aislada del filtrado AJAX ante una sincronización GLPI lenta."""
import statistics
import time
from datetime import timedelta
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.tickets.views import _usuarios_contadores


@override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class FiltroUsuariosGlpiTest(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user("glpi-perf@example.test", "Admin", "x", rol="admin")
        self.client.force_login(self.admin)

    def test_configuracion_glpi_se_lee_una_vez_por_peticion(self):
        with patch("apps.tickets.views.esta_activo_glpi", return_value=False) as activo:
            respuesta = self.client.get(reverse("tickets:usuarios"))
        self.assertEqual(respuesta.status_code, 200)
        activo.assert_called_once_with()

    def test_medir_filtro_ajax_ante_glpi_lento(self):
        tiempos = []

        def glpi_lento():
            time.sleep(.12)
            return None, "Servicio simulado no disponible"

        with patch("apps.tickets.views.esta_activo_glpi", return_value=True), patch("apps.tickets.views._glpi_sincronizar_cuentas", side_effect=glpi_lento) as sincronizar:
            for _ in range(5):
                sesion = self.client.session
                sesion.pop("_glpi_usuarios_sync", None)
                sesion.save()
                inicio = time.perf_counter()
                respuesta = self.client.get(reverse("tickets:usuarios"), {"q": "Admin"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
                tiempos.append((time.perf_counter() - inicio) * 1000)
                self.assertEqual(respuesta.status_code, 200)
        print(f"GLPI_AJAX n=5 media_ms={statistics.mean(tiempos):.2f} p95_ms={max(tiempos):.2f} llamadas_glpi={sincronizar.call_count}")
        self.assertEqual(sincronizar.call_count, 0)

    def test_apertura_normal_y_sincronizacion_forzada_se_conservan(self):
        with patch("apps.tickets.views.esta_activo_glpi", return_value=True), patch("apps.tickets.views._glpi_sincronizar_cuentas", return_value=(None, "No disponible")) as sincronizar:
            self.assertEqual(self.client.get(reverse("tickets:usuarios")).status_code, 200)
            self.assertEqual(sincronizar.call_count, 1)
            self.assertEqual(self.client.get(reverse("tickets:usuarios"), {"force_glpi": "1"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest").status_code, 200)
            self.assertEqual(sincronizar.call_count, 2)

    def test_busqueda_tecnicos_reutiliza_perfiles_obtenidos_en_la_peticion(self):
        client = Mock(available=True)
        client.list_users.return_value = [{"glpi_id": 90001, "login": "externo", "nombre_real": "Externo", "email": "externo@example.test", "activo_glpi": True}]
        with patch("apps.tickets.views.esta_activo_glpi", return_value=True), \
                patch("apps.tickets.views.configuracion_glpi", return_value={"base_url": "https://glpi.example.test/apirest.php"}), \
                patch("apps.tickets.views.GlpiClient", return_value=client):
            respuesta = self.client.get(reverse("tickets:usuarios"), {"rol": "tecnico", "q": "externo"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["glpi_remotos"]), 1)
        self.assertEqual(client.list_users.call_count, 1)

    def test_busqueda_reintenta_si_primera_consulta_no_da_perfiles(self):
        remoto = {"glpi_id": 90001, "login": "externo", "nombre_real": "Externo", "email": "externo@example.test", "activo_glpi": True}
        for primer_resultado in ([], RuntimeError("fallo simulado")):
            with self.subTest(primer_resultado=type(primer_resultado).__name__):
                client = Mock(available=True)
                client.list_users.side_effect = [primer_resultado, [remoto]]
                with patch("apps.tickets.views.esta_activo_glpi", return_value=True), \
                        patch("apps.tickets.views.configuracion_glpi", return_value={"base_url": "https://glpi.example.test/apirest.php"}), \
                        patch("apps.tickets.views.GlpiClient", return_value=client):
                    respuesta = self.client.get(reverse("tickets:usuarios"), {"rol": "tecnico", "q": "externo"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(len(respuesta.context["glpi_remotos"]), 1)
                self.assertEqual(client.list_users.call_count, 2)

    def test_contadores_usuarios_equivalen_a_conteos_individuales(self):
        usuario = get_user_model()
        usuario.objects.create_user("tecnico-contador@example.test", "Técnico", "x", rol="tecnico", glpi_user_id=123)
        usuario.objects.create_user("observador-contador@example.test", "Observador", "x", rol="observador", activo=False)
        usuario.objects.create_user("punto-contador@example.test", "Punto", "x", rol="usuario")
        usuario.objects.filter(pk=self.admin.pk).update(ultima_actividad=timezone.now())
        hace_7d = timezone.now() - timedelta(days=7)
        hace_10min = timezone.now() - timedelta(minutes=10)
        esperado = {
            "total": usuario.objects.count(),
            "n_usuarios_finales": usuario.objects.filter(rol="usuario").count(),
            "n_tecnicos": usuario.objects.filter(rol__in=["tecnico", "admin"]).count(),
            "n_observadores": usuario.objects.filter(rol="observador").count(),
            "n_tecnicos_glpi": usuario.objects.filter(rol__in=["tecnico", "admin"], glpi_user_id__isnull=False).count(),
            "n_nuevos": usuario.objects.filter(fecha_creacion__gte=hace_7d).count(),
            "n_en_linea": usuario.objects.filter(Q(ultima_actividad__gte=hace_10min) | Q(last_login__gte=hace_10min)).count(),
        }
        with self.assertNumQueries(1):
            resultado = _usuarios_contadores(hace_7d, hace_10min)
        self.assertEqual(resultado, esperado)
