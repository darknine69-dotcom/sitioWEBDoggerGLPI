"""Permisos por cuenta: el admin otorga cerrar/eliminar (usuarios) y reabrir."""

from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from apps.tickets.models import SecuenciaConsecutivo, Ticket
from apps.tickets.test_helpers import crear_ticket_prueba


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class PermisosRolesTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        User = get_user_model()
        self.admin = User.objects.create_user(
            email="adm@x.com", password="x", nombre="Adm", rol=User.Rol.ADMIN)
        self.usuario = User.objects.create_user(
            email="ana@x.com", password="x", nombre="Ana", rol=User.Rol.USUARIO)
        self.tec = User.objects.create_user(
            email="tec@x.com", password="x", nombre="Tec", rol=User.Rol.TECNICO)

    def _ticket(self, estado=Ticket.Estado.ABIERTO):
        return crear_ticket_prueba(
            titulo="T", descripcion="d", solicitante_nombre="Ana",
            solicitante_email="ana@x.com", estado=estado,
            tecnico_asignado=self.tec,
        )

    def test_restricciones_modulos_guardado_y_urls_directas(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("accounts:permisos"), {
            "modulos_cuenta": "1", "cuenta_modulos": self.tec.pk,
            "modulos_restringidos": ["calendario", "categorias", "papelera", "monitoreo"],
        })
        self.assertEqual(respuesta.status_code, 302)
        self.tec.refresh_from_db()
        self.assertIn("calendario", self.tec.modulos_restringidos)
        self.client.force_login(self.tec)
        for nombre in ("programador:panel_programador", "programador:datos", "tickets:categorias_arbol", "tickets:papelera", "tickets:tec_monitoreo"):
            with self.subTest(ruta=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 403)
        self.assertEqual(self.client.post(reverse("programador:agregar")).status_code, 403)
        self.assertContains(self.client.get(reverse("tickets:lista")), 'data-title="Calendario" hidden')

    def test_restricciones_no_autorizadas_ni_autorestriccion(self):
        self.client.force_login(self.tec)
        datos = {"modulos_cuenta": "1", "cuenta_modulos": self.tec.pk, "modulos_restringidos": ["calendario"]}
        self.assertEqual(self.client.post(reverse("accounts:permisos"), datos).status_code, 404)
        self.client.force_login(self.admin)
        datos["cuenta_modulos"] = self.admin.pk
        self.assertEqual(self.client.post(reverse("accounts:permisos"), datos).status_code, 302)
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.modulos_restringidos)

    def test_autoguardado_individual_preserva_otros_modulos_y_valida_rol(self):
        self.tec.preferencias_notificaciones = {"modulos_restringidos": ["calendario"], "correo_ans": False}
        self.tec.save(update_fields=["preferencias_notificaciones"])
        self.client.force_login(self.admin)
        url = reverse("accounts:permisos")
        datos = {"modulo_individual": "historial", "cuenta_modulos": self.tec.pk, "valor": "1"}
        self.assertEqual(self.client.post(url, datos).status_code, 200)
        self.tec.refresh_from_db()
        self.assertEqual(self.tec.modulos_restringidos, {"calendario", "historial"})
        self.assertFalse(self.tec.preferencias_notificaciones["correo_ans"])
        datos["modulo_individual"] = "reportes"
        self.assertEqual(self.client.post(url, datos).status_code, 400)
        self.client.force_login(self.tec)
        self.assertEqual(self.client.get(reverse("tickets:tec_historial")).status_code, 403)

    def test_modulos_admin_y_sin_restriccion(self):
        otro_admin = get_user_model().objects.create_user(email="otro@x.com", password="x", nombre="Otro", rol="admin")
        self.client.force_login(self.admin)
        self.client.post(reverse("accounts:permisos"), {"modulos_cuenta": "1", "cuenta_modulos": otro_admin.pk, "modulos_restringidos": ["reportes", "accesos"]})
        self.client.force_login(otro_admin)
        self.assertEqual(self.client.get(reverse("tickets:reportes")).status_code, 403)
        self.assertEqual(self.client.get(reverse("tickets:usuarios")).status_code, 403)
        self.assertEqual(self.client.post(reverse("tickets:usuario_guardar")).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:ajustes")).status_code, 200)

    def test_pagina_solo_admin_y_guarda(self):
        self.client.force_login(self.usuario)
        self.assertEqual(
            self.client.get(reverse("accounts:permisos")).status_code, 404)
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("accounts:permisos"))
        self.assertRedirects(respuesta, reverse("accounts:ajustes") + "#pagina")
        respuesta = self.client.get(reverse("accounts:ajustes"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Permisos por cuenta")
        html = self.client.get(reverse("tickets:dashboard")).content.decode()
        self.assertNotIn('sidebar-label">Configuración', html)
        respuesta = self.client.post(reverse("accounts:permisos"), {
            "uid": [str(self.admin.pk), str(self.usuario.pk)],
            f"perm_{self.usuario.pk}_cerrar": "1",
        })
        self.assertRedirects(respuesta, reverse("accounts:ajustes") + "#pagina")
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.puede_cerrar_tickets)
        self.assertFalse(self.usuario.puede_eliminar_tickets)

    def test_guardar_no_toca_a_quien_no_se_ve(self):
        otro = get_user_model().objects.create_user(
            email="otro@x.com", password="x", nombre="Otro",
            rol=get_user_model().Rol.USUARIO,
        )
        otro.puede_cerrar_tickets = False
        otro.save()
        self.client.force_login(self.admin)
        self.client.post(reverse("accounts:permisos"), {
            "uid": [str(self.usuario.pk)],
            f"perm_{self.usuario.pk}_cerrar": "1",
        })
        otro.refresh_from_db()
        self.assertFalse(otro.puede_cerrar_tickets)

    def test_guarda_pagina_general(self):
        from apps.tickets.models import ConfigSitio

        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("accounts:configuracion_pagina"), {
            "ajustes_pagina": "1",
            "ajustes_actividad_glpi": "1",
            "correo_soporte": "nuevo@dogger.com.co",
            "siguiente": reverse("accounts:ajustes") + "#pagina",
        })
        self.assertRedirects(respuesta, reverse("accounts:ajustes") + "#pagina")
        self.assertEqual(ConfigSitio.cargar().correo_soporte, "nuevo@dogger.com.co")

    def test_cerrar_y_eliminar_exigen_permiso(self):
        ticket = self._ticket()
        self.client.force_login(self.usuario)
        self.usuario.puede_cerrar_tickets = False
        self.usuario.puede_eliminar_tickets = False
        self.usuario.save()
        self.assertEqual(
            self.client.post(reverse("tickets:mi_api_cerrar", args=[ticket.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("tickets:mi_api_eliminar", args=[ticket.pk])).status_code,
            403,
        )

    def test_ticket_cerrado_no_puede_reabrirse(self):
        ticket = self._ticket(estado=Ticket.Estado.CERRADO)
        self.client.force_login(self.tec)
        respuesta = self.client.post(
            reverse("tickets:cambiar_estado", args=[ticket.pk]),
            {"estado": Ticket.Estado.ABIERTO, "next": "/panel/tickets/"},
            follow=True,
        )
        ticket.refresh_from_db()
        self.assertEqual(ticket.estado, Ticket.Estado.CERRADO)
        self.assertContains(respuesta, "no pueden volver a abrirse")

    def test_acciones_hasta_resuelto_y_cerrado(self):
        self._ticket(estado=Ticket.Estado.EN_PROGRESO)
        self.client.force_login(self.usuario)
        html = self.client.get(reverse("tickets:mi_panel")).content.decode()
        self.assertIn('data-action="eliminar"', html)
        self.assertIn('data-action="cerrar"', html)

    def test_saludo_predeterminado_en_chat(self):
        from django.contrib.staticfiles import finders

        with open(finders.find("js/chat-widget.js"), encoding="utf-8") as f:
            js = f.read()
        # Sin burbuja falsa: el saludo va en la caja del técnico y al
        # usuario le sale solo cuando el técnico le escribe de verdad.
        self.assertIn("¡Hola! Gracias por escribirnos", js)
        self.assertNotIn("Mesa de ayuda · Soporte", js)

    def test_crear_y_responder_exigen_permiso(self):
        from apps.tickets.models import Ticket

        ticket = crear_ticket_prueba(
            titulo="T", descripcion="d", solicitante_nombre="Ana",
            solicitante_email="ana@x.com", tecnico_asignado=self.tec,
        )
        self.client.force_login(self.usuario)
        for campo in ("puede_crear_tickets", "puede_responder_chat"):
            setattr(self.usuario, campo, False)
        self.usuario.save()
        respuesta = self.client.get(reverse("tickets:crear_ticket"))
        self.assertRedirects(respuesta, reverse("tickets:mi_panel"))
        respuesta = self.client.post(
            reverse("tickets:chat_responder", args=[ticket.pk]),
            {"mensaje": "Hola"},
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_ficha_muestra_permisos_y_whatsapp_obedece(self):
        from apps.tickets.models import ConfigSitio, Ticket

        self.client.force_login(self.admin)
        html = self.client.get(
            reverse("tickets:usuario_ficha", args=[self.usuario.pk])
        ).content.decode()
        for etiqueta in ("Cerrar", "Eliminar", "Crear", "Chatear"):
            self.assertIn(etiqueta, html)
        self.assertNotIn("Reabrir", html)
        cfg = ConfigSitio.cargar()
        cfg.whatsapp_activo = False
        cfg.save()
        ticket = crear_ticket_prueba(
            titulo="T", descripcion="d", solicitante_nombre="Ana",
            solicitante_email="ana@x.com",
        )
        self.client.force_login(self.usuario)
        html = self.client.get(
            reverse("tickets:mi_ticket", args=[ticket.pk])).content.decode()
        self.assertNotIn("btn-whatsapp", html)

    def test_atajos_por_defecto_segun_rol(self):
        for usuario, esperado in (
            (self.usuario, ("Nueva solicitud", "Mis solicitudes")),
        ):
            self.client.force_login(usuario)
            html = self.client.get(reverse("tickets:mi_panel")).content.decode()
            self.assertIn("axFab", html)
            for etiqueta in esperado:
                self.assertIn(etiqueta, html)
        html = self.client.get(reverse("tickets:mi_panel")).content.decode()
        self.assertNotIn(">Consultar ticket<", html)
        self.assertNotIn("action-float", html)

    def test_x_por_rol_tecnico_y_obs(self):
        tec = get_user_model().objects.create_user(
            email="t@x.com", password="x", nombre="T",
            rol=get_user_model().Rol.TECNICO,
        )
        self.client.force_login(tec)
        html = self.client.get(reverse("tickets:panel_tecnico")).content.decode()
        for etiqueta in ("Mis asignados", "Tickets"):
            self.assertIn(etiqueta, html)
        self.assertNotIn(">Consultar ticket<", html)
        obs = get_user_model().objects.create_user(
            email="o@x.com", password="x", nombre="O",
            rol=get_user_model().Rol.OBSERVADOR,
        )
        self.client.force_login(obs)
        html = self.client.get(reverse("tickets:obs_monitoreo")).content.decode()
        for etiqueta in ("Usuarios", "Todos"):
            self.assertIn(etiqueta, html)

    def test_encabezados_grises_y_titulos_por_pestana(self):
        from django.contrib.staticfiles import finders

        with open(finders.find("css/dogger-theme.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn(
            ".perm-lista .table-scroll table.obs-tabla thead th", css)
        with open(finders.find("js/dogger.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("TITULOS_AJUSTES", js)
        self.assertIn("Contraseña", js)

    def test_redes_en_footer_y_teams_en_contacto(self):
        from apps.tickets.models import ConfigSitio

        html = self.client.get(reverse("tickets:portal")).content.decode()
        self.assertIn("web.facebook.com/DoggerColombia", html)
        self.assertIn("instagram.com/dogger1996", html)
        self.assertNotIn("Teams de soporte", html)
        cfg = ConfigSitio.cargar()
        cfg.teams_activo = True
        cfg.teams_url = "https://teams.microsoft.com/l/chat/0/0"
        cfg.save()
        html = self.client.get(reverse("tickets:portal")).content.decode()
        self.assertIn("Teams de soporte", html)
        cfg.whatsapp_activo = False
        cfg.teams_activo = False
        cfg.save()
        from apps.tickets.models import Ticket

        ticket = crear_ticket_prueba(
            titulo="T", descripcion="d", solicitante_nombre="Ana",
            solicitante_email="ana@x.com",
        )
        self.client.force_login(self.usuario)
        html = self.client.get(
            reverse("tickets:mi_ticket", args=[ticket.pk])).content.decode()
        self.assertNotIn("btn-whatsapp", html)
        self.assertNotIn("btn-teams", html)

    def test_glpi_bloque_obedece_al_interruptor(self):
        from apps.tickets.models import ConfigSitio

        cfg = ConfigSitio.cargar()
        cfg.panel_mostrar_actividad_glpi = True
        cfg.save()
        self.client.force_login(self.admin)
        html = self.client.get(reverse("tickets:dashboard")).content.decode()
        self.assertIn("Actividad GLPI", html)
        cfg = ConfigSitio.cargar()
        cfg.panel_mostrar_actividad_glpi = False
        cfg.save()
        html = self.client.get(reverse("tickets:dashboard")).content.decode()
        self.assertNotIn("Actividad GLPI", html)

    def test_glpi_conexion_desde_panel_y_env(self):
        from apps.tickets.models import ConfigSitio
        from apps.tickets.services.glpi_client import GlpiClient, esta_activo

        self.client.force_login(self.usuario)
        self.assertEqual(
            self.client.post(reverse("accounts:configuracion_glpi"), {}).status_code,
            404,
        )
        self.client.force_login(self.admin)
        html = self.client.get(reverse("accounts:ajustes")).content.decode()
        self.assertIn("Conexión con la web de GLPI", html)
        respuesta = self.client.post(reverse("accounts:configuracion_glpi"), {
            "modo": "on", "base_url": "http://glpi.local/apirest.php",
            "app_token": "APP", "user_token": "USER", "timeout": "10",
            "accion": "guardar",
        })
        self.assertRedirects(respuesta, reverse("accounts:ajustes") + "#glpi")
        cfg = ConfigSitio.cargar()
        self.assertTrue(cfg.glpi_habilitado)
        self.assertEqual(cfg.glpi_base_url, "http://glpi.local/apirest.php")
        cliente = GlpiClient()
        self.assertTrue(cliente.enabled)
        self.assertTrue(esta_activo())
        self.assertEqual(cliente.timeout, 10)

    @override_settings(GLPI={})
    def test_glpi_probar_sin_datos_avisa(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(
            reverse("accounts:configuracion_glpi"),
            {"modo": "auto", "accion": "probar"}, follow=True,
        )
        self.assertContains(respuesta, "Faltan datos")
