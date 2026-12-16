from django.test import TransactionTestCase

from apps.tickets.models import SecuenciaConsecutivo, Ticket
from apps.tickets.test_helpers import crear_ticket_prueba
from apps.tickets.views import _dashboard_conteo_mes


class ConteoMesDashboardTest(TransactionTestCase):
    def test_equivale_a_los_conteos_individuales_y_respeta_filtros(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        for estado in (Ticket.Estado.ABIERTO, Ticket.Estado.EN_PROGRESO,
                       Ticket.Estado.RESUELTO, Ticket.Estado.CERRADO):
            crear_ticket_prueba(titulo=str(estado), solicitante_nombre="Prueba", estado=estado)
        for consulta in (Ticket.objects.all(), Ticket.objects.exclude(estado=Ticket.Estado.CERRADO),
                         Ticket.objects.filter(titulo="no existe")):
            esperado = {
                "total": consulta.count(),
                "abiertos": consulta.filter(estado=Ticket.Estado.ABIERTO).count(),
                "progreso": consulta.filter(estado=Ticket.Estado.EN_PROGRESO).count(),
                "resueltos": consulta.filter(estado__in=[Ticket.Estado.RESUELTO, Ticket.Estado.CERRADO]).count(),
            }
            with self.assertNumQueries(1):
                resultado = _dashboard_conteo_mes(consulta)
            self.assertEqual(resultado, esperado)
