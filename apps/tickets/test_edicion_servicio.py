from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.urls import reverse

from apps.tickets.models import SecuenciaConsecutivo
from apps.tickets.test_helpers import crear_ticket_prueba


class EdicionConConsecutivoTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        usuarios = get_user_model().objects
        self.usuario = usuarios.create_user("edicion@example.invalid", "Usuario", "clave", rol="usuario")
        self.otro = usuarios.create_user("ajeno@example.invalid", "Ajeno", "clave", rol="usuario")
        self.ticket = crear_ticket_prueba(titulo="Original", descripcion="Detalle original", solicitante_nombre="Usuario", solicitante_email=self.usuario.email)

    def test_edicion_ajax_preserva_identidad_y_rechaza_ajeno(self):
        url = reverse("tickets:mi_api_editar", args=[self.ticket.pk])
        datos = {"titulo": "Actualizado", "descripcion": "Detalle actualizado"}
        self.client.force_login(self.otro)
        self.assertEqual(self.client.post(url, datos).status_code, 404)
        self.client.force_login(self.usuario)
        identidad = (self.ticket.codigo, self.ticket.consecutivo_global, self.ticket.ans_limite_original)
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.titulo, self.ticket.descripcion), ("Actualizado", "Detalle actualizado"))
        self.assertEqual((self.ticket.codigo, self.ticket.consecutivo_global, self.ticket.ans_limite_original), identidad)

    def test_save_base_no_permite_eludir_identidad_ni_ans(self):
        original = (self.ticket.codigo, self.ticket.consecutivo_global, self.ticket.ans_limite_original)
        self.ticket.codigo = "DG-XX-9999"
        with self.assertRaisesRegex(ValueError, "save_base"):
            self.ticket.save_base()
        with self.assertRaisesRegex(ValueError, "save_base"):
            self.ticket.save_base(raw=True)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.codigo, self.ticket.consecutivo_global, self.ticket.ans_limite_original), original)
        self.ticket.titulo = "Edición legítima"
        self.ticket.save(update_fields=["titulo"])
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.titulo, "Edición legítima")

    def test_loaddata_actualiza_existente_sin_cambiar_identidad(self):
        import json
        import tempfile
        from pathlib import Path
        from django.core import serializers
        from django.core.management import call_command

        datos = json.loads(serializers.serialize("json", [self.ticket]))
        datos[0]["fields"]["titulo"] = "Actualizado desde fixture"
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "ticket.json"
            ruta.write_text(json.dumps(datos), encoding="utf-8")
            call_command("loaddata", str(ruta), verbosity=0)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.titulo, "Actualizado desde fixture")
        self.assertEqual(self.ticket.consecutivo_global, 1)

    def test_loaddata_rechaza_cambio_de_identidad_y_alta_directa(self):
        import json
        import tempfile
        from pathlib import Path
        from django.core import serializers
        from django.core.management import call_command

        original = json.loads(serializers.serialize("json", [self.ticket]))
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "ticket.json"
            for campo, valor in (("codigo", "DG-XX-9999"), ("consecutivo_global", 9999),
                                 ("ans_limite_original", "2030-01-01T00:00:00Z")):
                datos = json.loads(json.dumps(original))
                datos[0]["fields"][campo] = valor
                ruta.write_text(json.dumps(datos), encoding="utf-8")
                with self.subTest(campo=campo), self.assertRaises(ValueError):
                    call_command("loaddata", str(ruta), verbosity=0)
            datos = json.loads(json.dumps(original))
            datos[0]["pk"] = self.ticket.pk + 10000
            datos[0]["fields"]["codigo"] = "DG-XX-9999"
            datos[0]["fields"]["consecutivo_global"] = 9999
            ruta.write_text(json.dumps(datos), encoding="utf-8")
            with self.assertRaises(ValueError):
                call_command("loaddata", str(ruta), verbosity=0)
