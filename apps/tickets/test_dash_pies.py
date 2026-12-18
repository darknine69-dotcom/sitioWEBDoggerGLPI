"""Gráficas del panel y papelera de reciclaje.

Reproduce el caso del técnico: solo tiene tickets resueltos/cerrados, así que
las series que cuentan únicamente abiertas salían en blanco aunque tuviera
datos.
"""
import json
import re
from datetime import timedelta

from django.test import TransactionTestCase, override_settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Usuario
from apps.tickets.models import Categoria, SecuenciaConsecutivo, Ticket, TicketComentario
from apps.tickets.test_helpers import crear_ticket_prueba
from apps.tickets.views import _build_tecnico_dashboard


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class SmokeTestCase(TransactionTestCase):
    """Base de las pruebas del panel.

    El proyecto sirve los estáticos con el manifest de WhiteNoise, que exige
    `collectstatic`; sin este override, renderizar base.html revienta con
    "Missing staticfiles manifest entry".
    """
    @classmethod
    def _pre_setup(cls):
        super()._pre_setup()
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})


def ticket_fixture(**datos):
    if "codigo" not in datos:
        return crear_ticket_prueba(**datos)
    historico = MigrationExecutor(connection).loader.project_state().apps.get_model("tickets", "Ticket")
    creado = historico.objects.create(**datos)
    return Ticket.con_eliminados.get(pk=creado.pk)


class DashPiesTest(SmokeTestCase):
    def setUp(self):
        self.tecnico = Usuario.objects.create_user(
            email="tec@x.com", password="x", nombre="Tec", rol=Usuario.Rol.TECNICO
        )
        self.client.force_login(self.tecnico)
        self.cat_a = Categoria.objects.create(grupo="SIESA", nombre="Facturación")
        self.cat_b = Categoria.objects.create(grupo="POS", nombre="Impresora")

    def _ticket(self, estado, prioridad, categoria, titulo="T"):
        t = ticket_fixture(
            titulo=titulo,
            descripcion="d",
            prioridad=prioridad,
            estado=estado,
            solicitante_nombre="User",
            categoria=categoria,
        )
        t.tecnico_asignado = self.tecnico
        t.save()
        return t

    def test_admin_series_api_y_destinos_filtrados(self):
        from html import unescape
        admin = Usuario.objects.create_user(email="admin@x.com", nombre="Admin", rol="admin")
        self.client.force_login(admin)
        t = self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.URGENTE, self.cat_a)
        Ticket.objects.filter(pk=t.pk).update(fecha_creacion=timezone.now() - timedelta(days=11), tecnico_asignado=None)
        self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.ALTA, self.cat_b)
        filtros = {"periodo": "30", "categoria": self.cat_a.pk}
        r = self.client.get(reverse("tickets:dashboard"), filtros)
        datos = self.client.get(reverse("tickets:dashboard_data"), filtros).json()
        self.assertEqual(r.context["kpi_sparks"], datos["sparks"])
        self.assertEqual(r.context["kpi_sparks"]["sin_asignar"][-1], 1)
        enlaces = re.findall(r'<a class="dash-stat dash-hov-[^"]+" href="([^"]+)"', r.content.decode())
        destinos = [unescape(url) for url in enlaces if "origen_panel=1" in url]
        self.assertEqual(len(destinos), 8)
        for url, clave in zip(destinos, ("pendientes", "vencidos_pendientes", "sin_asignar",
                                        "resueltos_periodo", "urgentes", "altas", "sla_total", "vencidos")):
            lista = self.client.get(url)
            self.assertEqual(lista.context["page_obj"].paginator.count, r.context["stats"][clave], clave)

    def _dash(self):
        return json.loads(_build_tecnico_dashboard(self.tecnico.id))

    def test_lista_grafica_siete_dias_consecutivos_y_sin_inventar_eventos(self):
        anterior = self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_a, "Hace cuatro días")
        Ticket.objects.filter(pk=anterior.pk).update(fecha_creacion=timezone.now() - timedelta(days=4))
        self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_a, "Hoy")
        respuesta = self.client.get(reverse("tickets:lista"))
        historico = respuesta.context["ticket_kpi_historico"]
        self.assertEqual(len(historico["labels"]), 7)
        self.assertEqual(historico["series"]["total"], [0, 0, 1, 0, 0, 0, 1])

    def test_resumen_ejecutivo_nueve_graficas(self):
        admin = Usuario.objects.create_user(email="panel@example.com", password="x", nombre="Admin", rol="admin")
        self.client.force_login(admin)
        for _ in range(2):
            t = self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_a)
            Ticket.objects.filter(pk=t.pk).update(fecha_creacion=timezone.now() - timedelta(days=30))
        respuesta = self.client.get(reverse("tickets:reportes"))
        historico = respuesta.context["kpi_historico"]
        self.assertContains(respuesta, 'data-rpt-kpi="', count=9)
        self.assertEqual(len(historico["fechas"]), 9)
        for clave, fechas in historico["fechas"].items():
            self.assertEqual(len(fechas), 7)
            self.assertEqual(len(historico["series"][clave]), 7)
        for clave, cantidad in (("total", 2), ("abiertas", 2), ("usuarios", 1), ("tecnicos", 1)):
            self.assertEqual(historico["series"][clave], [0]*6 + [cantidad])

    def test_graficas_con_actividad_antigua(self):
        momento = timezone.now() - timedelta(days=35)
        for estado in (Ticket.Estado.ABIERTO, Ticket.Estado.EN_PROGRESO, Ticket.Estado.CERRADO):
            t = self._ticket(estado, Ticket.Prioridad.BAJA, self.cat_a)
            Ticket.objects.filter(pk=t.pk).update(fecha_creacion=momento)
        c = TicketComentario.objects.create(ticket=t, comentario="Seguimiento", es_presion=True)
        TicketComentario.objects.filter(pk=c.pk).update(fecha=momento)
        data = self.client.get(reverse("tickets:lista"), {"solo_indicadores":"1"}).json()["historico"]
        self.assertEqual(data["series"]["total"], [0]*7)
        for clave in ("total", "abiertas", "progreso", "con_presion"):
            serie = data["anteriores"][clave]
            self.assertEqual(serie["labels"][-1], timezone.localdate(momento).strftime("%d/%m/%Y"))
            self.assertEqual(serie["values"], [0]*6 + [3 if clave == "total" else 1])

    def test_cola_compartida_indicadores_y_graficas(self):
        url = reverse("tickets:lista")
        for n in (1, 2):
            t = self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_a)
            Ticket.objects.filter(pk=t.pk).update(tecnico_asignado=None)
            data = self.client.get(url, {"solo_indicadores": "1"}).json()
            for key in ("total", "abiertas", "sin_asignar"):
                self.assertEqual(data["stats"][key], n)
                self.assertEqual(data["historico"]["series"][key], [0]*6 + [n])
        self.assertEqual(self.client.get(url, {"mias":"1"}).context["stats"]["total"], 0)
        self._ticket(Ticket.Estado.EN_PROGRESO, Ticket.Prioridad.BAJA, self.cat_a)
        self._ticket(Ticket.Estado.CERRADO, Ticket.Prioridad.BAJA, self.cat_a)
        ticket_fixture(codigo="HD-9998", titulo="Histórico", estado=Ticket.Estado.RESUELTO,
                       tecnico_asignado_id=self.tecnico.pk, categoria_id=self.cat_a.pk)
        TicketComentario.objects.create(ticket=t, comentario="Seguimiento", es_presion=True)
        ctx = self.client.get(url, {"sv":"no-asignadas", "q":"inexistente"}).context
        for key, value in ctx["stats"].items():
            with self.subTest(key=key):
                self.assertEqual(ctx["ticket_kpi_historico"]["series"][key][-1], value)
                self.assertEqual(self.client.get(ctx["ticket_kpi_urls"][key]).context["page_obj"].paginator.count, value)

    def test_lista_cuenta_y_filtra_tickets_con_presion_sin_duplicarlos(self):
        presionado = self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_a, "Con seguimiento")
        self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_a, "Sin seguimiento")
        for _ in range(2):
            TicketComentario.objects.create(ticket=presionado, comentario="Seguimiento", es_presion=True)
        otro = Usuario.objects.create_user(email="otro@x.com", password="x", nombre="Otro", rol=Usuario.Rol.TECNICO)
        ajeno = self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_a, "Ajeno")
        ajeno.tecnico_asignado = otro
        ajeno.save()
        TicketComentario.objects.create(ticket=ajeno, comentario="Seguimiento", es_presion=True)
        TicketComentario.objects.create(ticket=presionado, comentario="Interno", es_presion=True, es_interno=True)
        respuesta = self.client.get(reverse("tickets:lista"), {"presion": "1"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["stats"]["con_presion"], 1)
        self.assertEqual([t.pk for t in respuesta.context["page_obj"].object_list], [presionado.pk])
        self.assertEqual(respuesta.context["ticket_kpi_historico"]["series"]["con_presion"], [0, 0, 0, 0, 0, 0, 1])
        self.assertContains(respuesta, 'data-ticket-spark="con_presion"')

    def test_lista_permite_quince_y_todos_con_busqueda(self):
        for i in range(17):
            self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_a, f"Caso prueba {i}")
        for cantidad, esperado in ((5, 5), (10, 10), (15, 15), (0, 17)):
            with self.subTest(cantidad=cantidad):
                respuesta = self.client.get(reverse("tickets:lista"), {"per_page": cantidad, "q": "Caso prueba"})
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(len(respuesta.context["page_obj"].object_list), esperado)
                self.assertEqual(respuesta.context["per_page"], cantidad)

    @staticmethod
    def _mapa(items):
        return {i["label"]: i["value"] for i in items}

    def test_solo_resueltos_no_deja_las_graficas_vacias(self):
        self._ticket(Ticket.Estado.RESUELTO, Ticket.Prioridad.BAJA, self.cat_b, "R1")
        self._ticket(Ticket.Estado.CERRADO, Ticket.Prioridad.ALTA, self.cat_a, "C1")
        d = self._dash()
        # por defecto (abiertas) no hay nada que mostrar
        self.assertEqual(d["pie_categoria"]["abiertas"], [])
        self.assertEqual(d["pie_prioridad"]["abiertas"], [])
        # pero "todas" ve los dos tickets
        cat = self._mapa(d["pie_categoria"]["todas"])
        self.assertEqual(sum(cat.values()), 2)
        self.assertIn("SIESA › Facturación", cat)
        self.assertIn("POS › Impresora", cat)
        pri = self._mapa(d["pie_prioridad"]["todas"])
        self.assertEqual(pri, {"Baja": 1, "Alta": 1})

    def test_pivote_cuenta_resuelta_por_marca_y_cerrada_por_estado(self):
        """Una resolución actual queda cerrada, pero conserva ambas métricas."""
        resuelta = self._ticket(
            Ticket.Estado.CERRADO, Ticket.Prioridad.ALTA, self.cat_a, "Resuelta"
        )
        from django.db.models import QuerySet
        QuerySet.update(Ticket.objects.filter(pk=resuelta.pk), fecha_resolucion=timezone.now())
        self._ticket(
            Ticket.Estado.CERRADO, Ticket.Prioridad.MEDIA, self.cat_a, "Cerrada"
        )

        filas = self._dash()["pivot"]["dimensiones"]["categoria"]["rows"]
        fila = next(f for f in filas if f["label"] == "SIESA › Facturación")
        self.assertEqual(fila["cerrado"], 2)
        self.assertEqual(fila["resueltos"], 1)
        self.assertTrue(next(t for t in fila["tickets"] if t["id"] == resuelta.pk)["resuelto"])

    def test_cada_ambito_solo_muestra_su_estado(self):
        self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.URGENTE, self.cat_a, "A1")
        self._ticket(Ticket.Estado.EN_PROGRESO, Ticket.Prioridad.ALTA, self.cat_a, "P1")
        self._ticket(Ticket.Estado.RESUELTO, Ticket.Prioridad.BAJA, self.cat_b, "R1")
        self._ticket(Ticket.Estado.CERRADO, Ticket.Prioridad.MEDIA, self.cat_b, "C1")
        d = self._dash()
        # abiertas = abierto + en progreso (2 tickets, misma categoría)
        abiertas = self._mapa(d["pie_categoria"]["abiertas"])
        self.assertEqual(abiertas, {"SIESA › Facturación": 2})
        for ambito, cat in (("en_progreso", "SIESA › Facturación"),
                            ("cerrados", "POS › Impresora")):
            self.assertEqual(self._mapa(d["pie_categoria"][ambito]), {cat: 1}, ambito)
        # "Resueltas" ya no agrupa estados: busca la marca de resolución. R1
        # está en estado "resuelto" (los antiguos), C1 se cerró sin marcar,
        # así que solo entra R1.
        self.assertEqual(
            self._mapa(d["pie_categoria"]["resueltos"]), {"POS › Impresora": 1}
        )
        self.assertEqual(d["pie_categoria"]["eliminados"], [])
        self.assertEqual(len(self._mapa(d["pie_categoria"]["todas"])), 2)  # 2 categorías
        # por prioridad cada estado cae en su nivel
        self.assertEqual(self._mapa(d["pie_prioridad"]["abiertas"]), {"Urgente": 1, "Alta": 1})
        self.assertEqual(self._mapa(d["pie_prioridad"]["cerrados"]), {"Media": 1})
        self.assertEqual(
            self._mapa(d["pie_prioridad"]["resueltos"]), {"Baja": 1}
        )

    def test_el_ambito_eliminados_solo_muestra_la_papelera(self):
        viva = self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.ALTA, self.cat_a, "Viva")
        muerta = self._ticket(Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, self.cat_b, "Muerta")
        muerta.mandar_a_la_papelera(self.tecnico)
        d = self._dash()
        # el ticket de la papelera sale en "eliminadas" y en "todas", pero no
        # en los estados: ya no está en operación.
        self.assertEqual(self._mapa(d["pie_categoria"]["eliminados"]), {"POS › Impresora": 1})
        self.assertEqual(self._mapa(d["pie_categoria"]["abiertas"]), {"SIESA › Facturación": 1})
        self.assertEqual(len(self._mapa(d["pie_categoria"]["todas"])), 2)
        # el pivote y los KPIs nunca cuentan lo eliminado: la categoría del
        # ticket borrado ni siquiera aparece.
        filas = {f["label"]: f for f in d["pivot"]["dimensiones"]["categoria"]["rows"]}
        self.assertEqual(list(filas), ["SIESA › Facturación"])
        self.assertEqual(filas["SIESA › Facturación"]["total"], 1)
        self.assertEqual(d["papelera_total"], 1)
        self.assertFalse(viva.en_la_papelera)
        self.assertTrue(Ticket.objects.filter(pk=muerta.pk).exists() is False)
        self.assertTrue(Ticket.con_eliminados.filter(pk=muerta.pk).exists())

    def test_el_panel_ofrece_los_tres_desplegables(self):
        self._ticket(Ticket.Estado.RESUELTO, Ticket.Prioridad.BAJA, self.cat_b, "R1")
        url = reverse("tickets:panel_tecnico")
        resp = self.client.get(url, {"vista": "panel"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="wCatScope"')
        self.assertContains(resp, 'id="wPrioScope"')
        for titulo in ("Solicitudes por categoría",
                       "Solicitudes por prioridad", "Solicitudes por período",
                       "Solicitudes recibidas", "Solicitudes vencidas (ANS)"):
            self.assertContains(resp, titulo)
        self.assertContains(resp, 'id="pivotDimLabel"')
        self.assertContains(resp, 'id="wComp20"')
        # los tres desplegables ofrecen los seis ámbitos
        for valor in ("abiertas", "en_progreso", "resueltos", "cerrados", "eliminados", "todas"):
            self.assertContains(resp, f'value="{valor}"')
        for valor in ("recibidas", "completadas"):
            self.assertContains(resp, f'value="{valor}"')
        # y el JSON trae una serie por ámbito
        datos = json.loads(resp.context["dash_json"])
        for clave in ("abiertas", "en_progreso", "resueltos", "cerrados", "eliminados", "todas"):
            self.assertIn(clave, datos["pie_categoria"])
            self.assertIn(clave, datos["comparativo"])
        self.assertEqual(len(datos["comparativo"]["resueltos"]["ok"]), 20)


class DashSancionesAnsTest(SmokeTestCase):
    """`sla` debe traer las claves que panel-dash.js lee: vencidos / riesgo."""

    def setUp(self):
        self.tecnico = Usuario.objects.create_user(
            email="tec@x.com", password="x", nombre="Tec", rol=Usuario.Rol.TECNICO
        )

    def _ticket(self, estado, titulo, ans_horas=8, duracion_horas=None):
        """ans_horas vive en la Categoria (en Ticket es propiedad)."""
        cat = Categoria.objects.create(
            grupo="SIESA", nombre=f"Cat {titulo}", ans_horas=ans_horas
        )
        t = ticket_fixture(
            titulo=titulo,
            descripcion="d",
            prioridad=Ticket.Prioridad.MEDIA,
            estado=estado,
            solicitante_nombre="User",
            categoria=cat,
        )
        t.tecnico_asignado = self.tecnico
        t.save()
        ahora = timezone.now()
        from django.db.models import QuerySet
        inicio = ahora - timedelta(days=3)
        historico = {"fecha_creacion": inicio, "ans_inicio_original": inicio,
                     "ans_limite_original": inicio + timedelta(hours=ans_horas)}
        if duracion_horas is None:
            # abierto y con el limite ANS ya vencido
            QuerySet.update(Ticket.objects.filter(pk=t.pk), **historico)
        else:
            # historia: creado hace 3 dias, cerrado despues de `duracion_horas`
            historico["fecha_cierre"] = inicio + timedelta(hours=duracion_horas)
            QuerySet.update(Ticket.objects.filter(pk=t.pk), **historico)
        t.refresh_from_db()
        return t

    def _sla(self):
        datos = json.loads(_build_tecnico_dashboard(self.tecnico.id))
        return datos["sla"]["por_tecnico"]

    def test_las_claves_son_las_que_el_js_espera(self):
        self._ticket(Ticket.Estado.ABIERTO, "Vencido")
        filas = self._sla()
        self.assertEqual(len(filas), 1)
        # el JS lee r.vencidos y r.riesgo: si faltan, la grafica sale en blanco
        self.assertIn("vencidos", filas[0])
        self.assertIn("riesgo", filas[0])
        self.assertEqual(filas[0]["vencidos"], 1)
        self.assertEqual(filas[0]["riesgo"], 0)
        self.assertNotIn("por-vencer", filas[0])

    def test_resuelto_fuera_de_ans_es_sancion(self):
        # se cerro 48h despues con ANS de 8h: infraccion consumada
        self._ticket(Ticket.Estado.RESUELTO, "Tarde", ans_horas=8, duracion_horas=48)
        filas = self._sla()
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["vencidos"], 1)

    def test_resuelto_dentro_de_ans_no_cuenta(self):
        self._ticket(Ticket.Estado.RESUELTO, "A tiempo", ans_horas=24, duracion_horas=2)
        self.assertEqual(self._sla(), [])


class PapeleraTest(SmokeTestCase):
    """El borrado es lógico: se puede restaurar y no se pierde nada."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            email="ad@x.com", password="x", nombre="Ad", rol=Usuario.Rol.ADMIN
        )
        self.tecnico = Usuario.objects.create_user(
            email="tec@x.com", password="x", nombre="Tec", rol=Usuario.Rol.TECNICO
        )
        self.cat = Categoria.objects.create(grupo="SIESA", nombre="Impresora")
        self.ticket = ticket_fixture(
            titulo="Se va a la papelera",
            descripcion="d",
            prioridad=Ticket.Prioridad.MEDIA,
            estado=Ticket.Estado.ABIERTO,
            solicitante_nombre="User",
            solicitante_email="u@x.com",
            categoria=self.cat,
        )
        self.ticket.tecnico_asignado = self.tecnico
        self.ticket.save()

    def test_eliminar_manda_a_la_papelera_y_no_borra(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("tickets:eliminar", args=[self.ticket.pk]))
        self.assertEqual(resp.status_code, 302)
        # el ticket sigue existiendo, pero invisible para la operación
        self.assertTrue(Ticket.con_eliminados.filter(pk=self.ticket.pk).exists())
        self.assertFalse(Ticket.objects.filter(pk=self.ticket.pk).exists())
        t = Ticket.con_eliminados.get(pk=self.ticket.pk)
        self.assertIsNotNone(t.eliminado_en)
        self.assertEqual(t.eliminado_por, self.admin)

    def test_restaurar_lo_devuelve_a_la_operacion(self):
        self.ticket.mandar_a_la_papelera(self.admin)
        self.client.force_login(self.admin)
        self.client.post(reverse("tickets:restaurar", args=[self.ticket.pk]))
        self.assertTrue(Ticket.objects.filter(pk=self.ticket.pk).exists())
        t = Ticket.objects.get(pk=self.ticket.pk)
        self.assertIsNone(t.eliminado_en)

    def test_motivo_papelera_se_conserva_en_historial_al_restaurar(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("tickets:eliminar", args=[self.ticket.pk]), {"motivo_eliminacion": "Solicitud duplicada"})
        self.client.post(reverse("tickets:restaurar", args=[self.ticket.pk]))
        comentario = self.ticket.comentarios.get()
        self.assertEqual(comentario.comentario, "Motivo de envío a la papelera: Solicitud duplicada")
        self.assertTrue(comentario.es_interno)
        self.assertEqual(comentario.usuario, self.admin)

    def test_purgar_es_el_unico_borrado_definitivo(self):
        self.ticket.mandar_a_la_papelera(self.admin)
        self.client.force_login(self.admin)
        self.client.post(reverse("tickets:purgar", args=[self.ticket.pk]))
        self.assertFalse(Ticket.con_eliminados.filter(pk=self.ticket.pk).exists())

    def test_la_papelera_la_ve_el_staff_y_no_el_punto_de_venta(self):
        """La comparten administrador y técnico: los dos gestionan tickets.

        El punto de venta no entra aquí — lo suyo es `mi_papelera`, que solo
        le muestra lo que él mismo canceló.
        """
        self.ticket.mandar_a_la_papelera(self.admin)
        url = reverse("tickets:papelera")

        self.client.force_login(self.tecnico)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.ticket.codigo)
        self.assertEqual(resp.context["total"], 1)

        self.client.force_login(self.admin)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.ticket.codigo)
        self.assertEqual(resp.context["total"], 1)

        punto = Usuario.objects.create_user(
            email="pv@x.com", password="x", nombre="Punto", rol=Usuario.Rol.USUARIO
        )
        self.client.force_login(punto)
        self.client.raise_request_exception = False
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_el_ticket_eliminado_desaparece_de_la_lista_y_del_detalle(self):
        self.client.force_login(self.admin)
        self.ticket.mandar_a_la_papelera(self.admin)
        lista = self.client.get(reverse("tickets:lista"))
        self.assertNotContains(lista, self.ticket.codigo)
        self.assertEqual(
            self.client.get(reverse("tickets:detalle", args=[self.ticket.pk])).status_code, 404
        )

class CodigoTicketTest(SmokeTestCase):
    """El código es único en toda la base, papelera incluida."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            email="adm@x.com", password="x", nombre="Adm", rol=Usuario.Rol.ADMIN
        )

    def _crear(self, titulo="T"):
        return ticket_fixture(
            titulo=titulo, descripcion="d",
            solicitante_nombre="User", solicitante_email="u@x.com",
        )

    def test_el_codigo_nunca_reutiliza_el_de_un_ticket_eliminado(self):
        primero = self._crear("Primero")
        segundo = self._crear("Segundo")
        primero.mandar_a_la_papelera(self.admin)

        # El vivo sigue marcando el máximo, así que el nuevo no puede chocar.
        tercero = self._crear("Tercero")

        codigos = set(Ticket.con_eliminados.values_list("codigo", flat=True))
        self.assertEqual(len(codigos), 3)
        self.assertNotEqual(tercero.codigo, primero.codigo)
        self.assertEqual(tercero.codigo, "DG-XX-0003")

    def test_se_puede_crear_despues_de_borrar_todo_el_historico(self):
        for i in range(3):
            self._crear(f"T{i}").mandar_a_la_papelera(self.admin)
        self.assertEqual(Ticket.objects.count(), 0)

        nuevo = self._crear("Nuevo")

        self.assertIsNotNone(nuevo.pk)
        self.assertEqual(nuevo.codigo, "DG-XX-0004")

    def test_codigo_con_iniciales_de_punto_y_acentos(self):
        ticket = ticket_fixture(
            titulo="T", descripcion="d", solicitante_nombre="User",
            solicitante_punto="Éxito Colombia",
        )
        self.assertEqual(ticket.codigo, "DG-EX-0001")

    def test_consecutivo_respeta_codigos_anteriores(self):
        ticket_fixture(codigo="HD-0051", titulo="Anterior", descripcion="d", solicitante_nombre="User")
        # Refleja el contador inicializado por la migración de datos históricos.
        SecuenciaConsecutivo.objects.filter(pk=1).update(ultimo=51)
        ticket = ticket_fixture(titulo="Nuevo", descripcion="d", solicitante_nombre="User", solicitante_punto="Norte")
        self.assertEqual(ticket.codigo, "DG-NO-0052")

    def test_consulta_publica_acepta_codigos_nuevos_y_anteriores(self):
        anterior = ticket_fixture(codigo="HD-0051", titulo="Anterior", descripcion="d", solicitante_nombre="User")
        nuevo = ticket_fixture(titulo="Nuevo", descripcion="d", solicitante_nombre="User", solicitante_punto="Norte")
        for ticket in (anterior, nuevo):
            with self.subTest(codigo=ticket.codigo):
                respuesta = self.client.get(reverse("tickets:consultar"), {"codigo": ticket.codigo.lower()})
                self.assertEqual(respuesta.context["ticket"].pk, ticket.pk)


class FiltroResueltasTest(SmokeTestCase):
    """Marcar resuelto cierra el ticket, y los filtros lo reflejan.

    Al resolver, el ticket queda cerrado y se registra la fecha de
    resolución. `estado` por sí solo no alcanza: un ticket se puede cerrar
    directo desde abierto o en progreso, y ese no cuenta como resuelto. Por
    eso el filtro de "Resueltas" busca la marca y no el estado.
    """

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            email="adm@x.com", password="x", nombre="Adm", rol=Usuario.Rol.ADMIN
        )
        self.client.force_login(self.admin)
        self.cat = Categoria.objects.create(grupo="SIESA", nombre="General")

    def _ticket(self, estado, titulo="T", resuelta=False):
        t = ticket_fixture(
            titulo=titulo,
            descripcion="d",
            prioridad=Ticket.Prioridad.MEDIA,
            estado=estado,
            solicitante_nombre="User",
            categoria=self.cat,
        )
        if resuelta:
            from django.db.models import QuerySet
            QuerySet.update(Ticket.objects.filter(pk=t.pk), fecha_resolucion=timezone.now())
            t.refresh_from_db()
        return t

    def _listado(self, estado):
        r = self.client.get(reverse("tickets:lista"), {"estado": estado, "per_page": 0})
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_lista_muestra_primero_el_ticket_mas_reciente(self):
        nuevo = self._ticket(
            Ticket.Estado.ABIERTO, Ticket.Prioridad.BAJA, "Nuevo"
        )
        antiguo_urgente = self._ticket(
            Ticket.Estado.ABIERTO, Ticket.Prioridad.URGENTE, "Antiguo urgente"
        )
        Ticket.objects.filter(pk=antiguo_urgente.pk).update(
            fecha_creacion=timezone.now() - timedelta(days=2)
        )

        respuesta = self.client.get(
            reverse("tickets:lista"), {"per_page": 0}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["tickets"][0].pk, nuevo.pk)

    def test_marcar_resuelto_cierra_el_ticket(self):
        t = self._ticket(Ticket.Estado.EN_PROGRESO, "ZK-Progreso")
        r = self.client.post(
            reverse("tickets:cambiar_estado", args=[t.pk]),
            {"estado": Ticket.Estado.RESUELTO, "next": "/panel/tickets/"},
        )
        self.assertEqual(r.status_code, 302)
        t.refresh_from_db()
        self.assertEqual(t.estado, Ticket.Estado.CERRADO)
        self.assertIsNotNone(t.fecha_resolucion, "debe quedar registrada la resolución")
        self.assertIsNotNone(t.fecha_cierre)
        self.assertTrue(t.fue_resuelto)
        self.assertTrue(t.esta_cerrado)

    def test_no_reabrir_conserva_la_marca_de_resolucion(self):
        t = self._ticket(Ticket.Estado.CERRADO, "ZK-Cerrada", resuelta=True)
        self.client.post(
            reverse("tickets:cambiar_estado", args=[t.pk]),
            {"estado": Ticket.Estado.ABIERTO, "next": "/panel/tickets/"},
        )
        t.refresh_from_db()
        self.assertIsNotNone(t.fecha_resolucion)
        self.assertTrue(t.fue_resuelto)
        self.assertEqual(t.estado, Ticket.Estado.CERRADO)

    def test_filtrar_por_resuelto_trae_solo_los_resueltos(self):
        # Este se resolvió: al resolverlo se cerró, así que cuenta.
        self._ticket(Ticket.Estado.CERRADO, "ZK-Resuelta", resuelta=True)
        # Este se cerró directo, sin pasar por "marcar resuelto".
        self._ticket(Ticket.Estado.CERRADO, "ZK-Solo-cerrada")
        self._ticket(Ticket.Estado.ABIERTO, "ZK-Abierta")

        html = self._listado(Ticket.Estado.RESUELTO)
        self.assertIn("ZK-Resuelta", html)
        self.assertNotIn("ZK-Solo-cerrada", html)
        self.assertNotIn("ZK-Abierta", html)

    def test_cerrado_trae_las_cerradas_sean_resueltas_o_no(self):
        self._ticket(Ticket.Estado.CERRADO, "ZK-Resuelta", resuelta=True)
        self._ticket(Ticket.Estado.CERRADO, "ZK-Solo-cerrada")

        html = self._listado(Ticket.Estado.CERRADO)
        self.assertIn("ZK-Resuelta", html)
        self.assertIn("ZK-Solo-cerrada", html)

    def test_el_chip_de_resueltas_cuadra_con_el_listado(self):
        self._ticket(Ticket.Estado.CERRADO, "ZK-Resuelta", resuelta=True)
        self._ticket(Ticket.Estado.CERRADO, "ZK-Solo-cerrada")
        self._ticket(Ticket.Estado.ABIERTO, "ZK-Abierta")

        html = self._listado(Ticket.Estado.RESUELTO)
        esperado = Ticket.objects.filter(fecha_resolucion__isnull=False).count()
        chip = re.search(r'dash-stat-value st-resueltos">(\d+)</span>', html)
        self.assertIsNotNone(chip, "no se encontro la tarjeta de resueltas")
        self.assertEqual(int(chip.group(1)), esperado)
        self.assertEqual(esperado, 1)

    def test_indicadores_con_diseno_del_panel(self):
        import re

        self._ticket(Ticket.Estado.ABIERTO, "ZK-Abierta")
        html = self.client.get(reverse("tickets:lista")).content.decode()
        clases = set(re.findall(r"dash-hov-[a-z-]+", html))
        for esperada in (
            "dash-hov-total", "dash-hov-abiertos", "dash-hov-progreso",
            "dash-hov-resueltos", "dash-hov-cerrados", "dash-hov-sla-no",
        ):
            self.assertIn(esperada, clases)
        self.assertNotIn("stat-chip", html)

    def test_en_resueltas_salen_los_dos_distintivos(self):
        # En el filtro de resueltas sale solo "Resuelto" (ya no van pegados).
        self._ticket(Ticket.Estado.CERRADO, "ZK-Resuelta", resuelta=True)
        html = self._listado(Ticket.Estado.RESUELTO)
        self.assertEqual(html.count("status-pill status-resuelto"), 2)  # tabla y tarjetas
        self.assertNotIn("status-pill status-cerrado", html)

    def test_en_cerradas_solo_sale_el_distintivo_cerrado(self):
        # Aunque se haya resuelto, en el filtro de cerradas solo se ve
        # "Cerrado": es lo que se está mirando en esa lista.
        self._ticket(Ticket.Estado.CERRADO, "ZK-Resuelta", resuelta=True)
        self._ticket(Ticket.Estado.CERRADO, "ZK-Solo-cerrada")
        html = self._listado(Ticket.Estado.CERRADO)
        self.assertNotIn("status-pill status-resuelto", html)
        self.assertEqual(html.count("status-pill status-cerrado"), 4)  # tabla y tarjetas

    def test_una_abierta_conserva_su_unico_distintivo(self):
        self._ticket(Ticket.Estado.ABIERTO, "ZK-Abierta")
        html = self._listado(Ticket.Estado.ABIERTO)
        self.assertIn("status-pill status-abierto", html)
        self.assertNotIn("status-pill status-resuelto", html)
        self.assertNotIn("status-pill status-cerrado", html)

    def test_cierre_directo_no_muestra_resuelto_sin_filtro(self):
        self._ticket(Ticket.Estado.CERRADO, "Solo cerrado")
        html = self.client.get(reverse("tickets:lista"), {"per_page": 0}).content.decode()
        self.assertIn("status-pill status-cerrado", html)
        self.assertNotIn("status-pill status-resuelto", html)

    def test_los_mensajes_de_confirmacion_avisan_la_accion(self):
        """Al cambiar de estado se avisa qué va a pasar antes de hacerlo."""
        html = self.client.get(reverse("tickets:lista")).content.decode()
        self.assertIn("Se activará el trabajo del técnico", html)
        self.assertIn("se cerrará", html)
        self.assertIn("¿Continuar?", html)

    def test_el_comentario_de_la_plantilla_no_se_imprime(self):
        """Un {# #} de varias lineas no lo reconoce Django y se veria en pantalla."""
        self._ticket(Ticket.Estado.ABIERTO, "ZK-Abierta")
        html = self._listado(Ticket.Estado.ABIERTO)
        self.assertNotIn("{#", html)
        self.assertNotIn("#}", html)

    def test_detalle_con_actividad_abierta_y_seguimiento_unido(self):
        ticket = self._ticket(Ticket.Estado.ABIERTO, "ZK-Abierta")
        html = self.client.get(
            reverse("tickets:detalle", args=[ticket.pk])
        ).content.decode()
        self.assertIn('id="td-followup-list"', html)
        self.assertIn(".td-followup-list { max-height:150px; overflow-y:auto", html)
        self.assertIn('aria-label="Seguimientos del ticket; desplázate para ver más"', html)
        self.assertIn("Agregar seguimiento", html)
        self.assertIn('name="action" value="comentario"', html)
        self.assertNotIn("corp-notif-toggle", html)

    def test_graficos_con_titulos_hover_y_colores(self):
        from django.contrib.staticfiles import finders

        with open(finders.find("js/panel-dash.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("chart-refresh-btn", js)
        self.assertIn('Recargar el gráfico', js)
        # Tipos en colores, no en gris.
        self.assertIn('fill="#D62B1F"', js)
        self.assertIn('stroke="#2563EB"', js)
        with open(finders.find("css/dogger-theme.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn(".chart-card .dash-head-tools", css)
        self.assertIn("hover: none", css)
        self.assertIn("justify-content: center;", css)
        self.assertIn("repeat(auto-fit, minmax(150px, 1fr))", css)

    def test_tecnicos_en_tarjetas_con_foto_y_semaforo(self):
        import json

        from django.contrib.staticfiles import finders

        self._ticket(Ticket.Estado.ABIERTO, "ZK-Abierta")
        datos = json.loads(self.client.get(
            reverse("tickets:panel_tecnico"), {"vista": "panel"}).context["dash_json"])
        filas = datos["pivot"]["dimensiones"]["tecnico"]["rows"]
        self.assertTrue(filas)
        self.assertIn("foto", filas[0])
        self.assertIn("clave", filas[0])
        with open(finders.find("js/panel-dash.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertNotIn("renderPivotCards", js)
        self.assertIn("pivot-lead", js)

    def test_ventanita_compacta_y_unificada(self):
        from django.contrib.staticfiles import finders

        html = self.client.get(
            reverse("tickets:panel_tecnico"), {"vista": "panel"}).content.decode()
        # Sin CSS duplicado en plantillas: una sola fuente global.
        self.assertNotIn(".pivot-pop-ticket {", html)
        with open(finders.find("css/dogger-theme.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn(".pivot-pop {", css)
        self.assertIn("width: 248px", css)
        self.assertIn("font-family: var(--font-corp)", css)
        self.assertIn("position: fixed", css)
