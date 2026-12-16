from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import QuerySet
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.urls import reverse

from apps.tickets.models import Categoria, SecuenciaConsecutivo, Ticket, TicketAjusteANS, TicketTransicionANS
from apps.tickets.test_helpers import crear_ticket_prueba
from apps.tickets.services.motor_ans import calcular_ans, evaluar_lote, historial_ans
from apps.tickets.views import _agrupar_vencidos, _build_tecnico_dashboard, _dashboard_atencion, _dashboard_evaluacion_ans, _dashboard_metricas, _dashboard_sparks, _reportes_metricas_kpis, _tecnicos_resumen
from apps.tickets.views_observador import _contar_por_estado


class HistorialANSPersistidoTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        self.actor = get_user_model().objects.create_user(email="historial@example.invalid", nombre="Admin", password="x", rol="admin")
        self.ticket = crear_ticket_prueba(titulo="Historial", descripcion="Prueba", solicitante_nombre="Prueba", prioridad="alta")
        self.inicio = self.ticket.ans_inicio_original
        self.original = self.ticket.ans_limite_original

    def evento(self, tipo, horas, ciclo):
        return TicketTransicionANS.objects.create(ticket=self.ticket, actor=self.actor, tipo=tipo, ciclo=ciclo,
            estado_anterior="abierto", estado_nuevo="resuelto", ocurrido_en=self.inicio + timedelta(hours=horas))

    def test_agrupacion_reutiliza_resultados_sin_consultas(self):
        tickets = [self.ticket]
        dimension = lambda ticket: (ticket.prioridad, ticket.prioridad)
        esperado = _agrupar_vencidos(tickets, dimension)
        resultados = evaluar_lote(tickets, permitir_provisional=True)
        with self.assertNumQueries(0):
            obtenido = _agrupar_vencidos(tickets, dimension, resultados=resultados)
        self.assertEqual(obtenido, esperado)

    def test_filtro_ans_panel_coincide_con_tabla_y_paginacion(self):
        from types import SimpleNamespace
        otro = crear_ticket_prueba(titulo='Otro ANS', descripcion='Prueba', solicitante_nombre='Prueba')
        self.client.force_login(self.actor)
        def resultados(tickets):
            return timezone.now(), {t.pk: (SimpleNamespace(estado='vencido' if t.pk == self.ticket.pk else 'vigente'), None) for t in tickets}
        with patch('apps.tickets.views._dashboard_evaluacion_ans', side_effect=resultados):
            respuesta = self.client.get(reverse('tickets:lista'), {'ans': 'vencidos'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.ticket.codigo)
        self.assertNotContains(respuesta, otro.codigo)
        self.assertEqual(respuesta.context['page_obj'].paginator.count, 1)

    def test_lote_ambos_modos_equivale_a_evaluaciones_separadas(self):
        tickets = [self.ticket, crear_ticket_prueba(titulo="Provisional", solicitante_nombre="Prueba")]
        tickets[1].ans_verificacion = "desconocido"
        instante = timezone.now()
        estricto = evaluar_lote(tickets, ahora=instante)
        operativo = evaluar_lote(tickets, ahora=instante, permitir_provisional=True)
        with self.assertNumQueries(1):
            pares = evaluar_lote(tickets, ahora=instante, ambos_modos=True)
        self.assertEqual({pk: par[0] for pk, par in pares.items()}, estricto)
        self.assertEqual({pk: par[1] for pk, par in pares.items()}, operativo)

    def test_lote_verificado_terminal_con_historial_conserva_ambos_resultados(self):
        self.evento("resolucion", 2, 1)
        self.ticket.ans_verificacion = "verificado"
        self.ticket.estado = Ticket.Estado.RESUELTO
        self.ticket.fecha_resolucion = self.inicio + timedelta(hours=2)
        instante = timezone.now()
        estricto = evaluar_lote([self.ticket], ahora=instante)
        operativo = evaluar_lote([self.ticket], ahora=instante, permitir_provisional=True)
        pares = evaluar_lote([self.ticket], ahora=instante, ambos_modos=True)
        self.assertEqual(pares[self.ticket.pk], (estricto[self.ticket.pk], operativo[self.ticket.pk]))

    def test_panel_comparte_instantanea_entre_metricas_y_series(self):
        tickets = [self.ticket]
        instante = timezone.now()
        with patch("django.utils.timezone.now", return_value=instante):
            esperado_metricas = _dashboard_metricas(tickets)
            esperado_series = _dashboard_sparks(tickets)
            evaluacion = _dashboard_evaluacion_ans(tickets)
            with self.assertNumQueries(3):
                metricas = _dashboard_metricas(tickets, evaluacion_ans=evaluacion)
            with self.assertNumQueries(0):
                series = _dashboard_sparks(tickets, evaluacion_ans=evaluacion)
        self.assertEqual(metricas, esperado_metricas)
        self.assertEqual(series, esperado_series)

    def test_resumen_y_atencion_comparten_instantanea_ans(self):
        self.ticket.tecnico_asignado_id = self.actor.pk
        tickets = [self.ticket]
        with patch("django.utils.timezone.now", return_value=timezone.now()):
            esperado_resumen = _tecnicos_resumen(tickets)
            esperado_atencion = _dashboard_atencion(tickets)
            evaluacion = _dashboard_evaluacion_ans(tickets)
            with self.assertNumQueries(1):
                resumen = _tecnicos_resumen(tickets, evaluacion_ans=evaluacion)
            with self.assertNumQueries(0):
                atencion = _dashboard_atencion(tickets, evaluacion_ans=evaluacion)
        self.assertEqual(resumen, esperado_resumen)
        self.assertEqual(atencion, esperado_atencion)

    def test_dos_ciclos_y_ajuste_posterior_no_cambia_primero(self):
        self.evento("resolucion", 7, 1)
        self.evento("cierre", 7.5, 1)
        self.evento("reapertura", 9, 2)
        TicketAjusteANS.objects.create(ticket=self.ticket, actor=self.actor, version=1, clave="historial-test",
            motivo="Prueba", limite_anterior=self.original, limite_nuevo=self.original + timedelta(hours=8),
            creado_en=self.inicio + timedelta(hours=10))
        Ticket.objects.filter(pk=self.ticket.pk)._reservar_version_ajuste(1)
        self.ticket.refresh_from_db()
        self.evento("resolucion", 12, 2)
        self.evento("cierre", 13, 2)
        with CaptureQueriesContext(connection) as consultas:
            resultados = historial_ans(self.ticket)
        self.assertEqual([r.estado for r in resultados], ["cumplido", "cumplido", "reapertura", "cumplido", "cumplido"])
        self.assertEqual(resultados[0].limite, self.original)
        self.assertEqual(resultados[-1].limite, self.original + timedelta(hours=8))
        self.assertLessEqual(len(consultas), 2)
        self.assertTrue(all(not q["sql"].lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE")) for q in consultas))

    def test_orden_ambiguo_y_version_incompleta(self):
        self.evento("resolucion", 7, 1)
        TicketAjusteANS.objects.create(ticket=self.ticket, actor=self.actor, version=1, clave="ambiguo-test",
            motivo="Prueba", limite_anterior=self.original, limite_nuevo=self.original + timedelta(hours=1),
            creado_en=self.inicio + timedelta(hours=7))
        Ticket.objects.filter(pk=self.ticket.pk)._reservar_version_ajuste(1)
        self.ticket.refresh_from_db()
        self.assertEqual(historial_ans(self.ticket)[0].calidad, "sin_informacion")
        Ticket.objects.filter(pk=self.ticket.pk)._reservar_version_ajuste(2)
        self.ticket.refresh_from_db()
        self.assertIsNone(historial_ans(self.ticket)[0].cumplimiento)

    def test_lotes_ajustados_consultan_numero_constante_y_no_guardan_cache(self):
        tickets = [self.ticket]
        for numero in range(8):
            tickets.append(crear_ticket_prueba(titulo=f"Lote {numero}", descripcion="Prueba", solicitante_nombre="Prueba", prioridad="alta"))
        for indice, ticket in enumerate(tickets):
            TicketAjusteANS.objects.create(ticket=ticket, actor=self.actor, version=1, clave=f"lote-{indice}",
                motivo="Prueba", limite_anterior=ticket.ans_limite_original,
                limite_nuevo=ticket.ans_limite_original + timedelta(hours=2), creado_en=ticket.ans_inicio_original + timedelta(minutes=1))
            Ticket.objects.filter(pk=ticket.pk)._reservar_version_ajuste(1)
            ticket.refresh_from_db()
        for cantidad in (1, len(tickets)):
            with self.assertNumQueries(2):
                lote = evaluar_lote(tickets[:cantidad], ahora=self.inicio + timedelta(hours=3), incluir_historial=True)
            for ticket in tickets[:cantidad]:
                self.assertEqual(lote[ticket.pk][0], calcular_ans(ticket, ahora=self.inicio + timedelta(hours=3)))
        ticket = tickets[0]
        primero = evaluar_lote([ticket])[ticket.pk].limite
        TicketAjusteANS.objects.create(ticket=ticket, actor=self.actor, version=2, clave="lote-nuevo",
            motivo="Prueba", limite_anterior=primero, limite_nuevo=primero + timedelta(hours=1),
            creado_en=ticket.ans_inicio_original + timedelta(minutes=2))
        Ticket.objects.filter(pk=ticket.pk)._reservar_version_ajuste(2)
        self.assertEqual(ticket.ans_version_ajuste, 1)
        self.assertEqual(evaluar_lote([ticket])[ticket.pk].limite, primero + timedelta(hours=1))
        self.assertEqual(ticket.ans_version_ajuste, 1)

    def test_historicos_provisionales_cargan_categorias_por_lote(self):
        categoria = Categoria.objects.create(grupo="Prueba", nombre="Lote", ans_horas=8)
        tickets = [crear_ticket_prueba(titulo=f"Legado {i}", descripcion="Prueba", solicitante_nombre="Prueba", categoria=categoria) for i in range(5)]
        for ticket in tickets:
            QuerySet.update(Ticket.objects.filter(pk=ticket.pk), ans_duracion_original=None,
                            ans_inicio_original=None, ans_limite_original=None, ans_verificacion="desconocido")
        tickets = list(Ticket.objects.filter(pk__in=[ticket.pk for ticket in tickets]))
        with self.assertNumQueries(2):
            resultados = evaluar_lote(tickets, permitir_provisional=True)
        self.assertTrue(all(resultado.provisional for resultado in resultados.values()))

    def test_reapertura_sin_terminal_no_produce_cumplimiento_verificado(self):
        self.evento("reapertura", 2, 2)
        self.evento("resolucion", 3, 2)
        self.assertTrue(all(r.calidad == "sin_informacion" for r in historial_ans(self.ticket)))

    def test_resolucion_duplicada_invalida_eventos_posteriores(self):
        self.evento("resolucion", 2, 1)
        self.evento("resolucion", 3, 1)
        self.evento("cierre", 4, 1)
        resultados = historial_ans(self.ticket)
        self.assertEqual(resultados[0].estado, "cumplido")
        self.assertTrue(all(r.calidad == "sin_informacion" for r in resultados[1:]))

    def test_evento_de_ciclo_incompleto_no_se_da_por_verificado(self):
        self.evento("resolucion", 2, 2)
        self.assertEqual(historial_ans(self.ticket)[0].calidad, "sin_informacion")

    def test_consultas_constantes_en_lotes_y_reporte(self):
        tickets = [self.ticket]
        for indice in range(199):
            tickets.append(crear_ticket_prueba(titulo=f"Carga {indice}", descripcion="Prueba", solicitante_nombre="Prueba", prioridad="alta"))
        for cantidad in (1, 10, 50, 200):
            with self.subTest(cantidad=cantidad):
                with self.assertNumQueries(2):
                    evaluar_lote(tickets[:cantidad], incluir_historial=True)
                with self.assertNumQueries(1):
                    _reportes_metricas_kpis(tickets[:cantidad])
                with self.assertNumQueries(4):
                    _dashboard_metricas(tickets[:cantidad])
                with self.assertNumQueries(1):
                    _dashboard_sparks(tickets[:cantidad])

    def test_dashboard_tecnico_no_consulta_ajustes_por_ticket(self):
        tickets = [self.ticket]
        for numero in range(9):
            tickets.append(crear_ticket_prueba(titulo=f"Panel {numero}", descripcion="Prueba", solicitante_nombre="Prueba", prioridad="alta"))
        for numero, ticket in enumerate(tickets):
            TicketAjusteANS.objects.create(ticket=ticket, actor=self.actor, version=1, clave=f"panel-{numero}",
                motivo="Prueba", limite_anterior=ticket.ans_limite_original,
                limite_nuevo=ticket.ans_limite_original + timedelta(hours=2), creado_en=ticket.ans_inicio_original + timedelta(minutes=1))
            Ticket.objects.filter(pk=ticket.pk)._reservar_version_ajuste(1)
        counts = []
        tabla_ajuste = TicketAjusteANS._meta.db_table.lower()
        tabla_transicion = TicketTransicionANS._meta.db_table.lower()
        for cantidad in (1, 10):
            consulta = Ticket.objects.filter(pk__in=[ticket.pk for ticket in tickets[:cantidad]])
            with CaptureQueriesContext(connection) as consultas:
                _build_tecnico_dashboard(consulta=consulta, incluir_pivot=False)
            counts.append(sum(tabla_ajuste in q["sql"].lower() or tabla_transicion in q["sql"].lower() for q in consultas))
        self.assertEqual(counts[0], counts[1], counts)
        conteos_observador = []
        for cantidad in (1, 10):
            consulta = Ticket.objects.filter(pk__in=[ticket.pk for ticket in tickets[:cantidad]])
            with CaptureQueriesContext(connection) as consultas:
                _contar_por_estado(consulta)
            conteos_observador.append(sum(tabla_ajuste in q["sql"].lower() or tabla_transicion in q["sql"].lower() for q in consultas))
        self.assertEqual(conteos_observador, [1, 1])
