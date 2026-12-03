from django.test import TestCase
from django.utils import timezone
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.tickets.models import Ticket


class IdentidadTicketInmutableTest(TestCase):
    def setUp(self):
        # Representa un ticket histórico sin consecutivo numérico.
        estado = MigrationExecutor(connection).loader.project_state()
        ticket_historico = estado.apps.get_model("tickets", "Ticket")
        historico = ticket_historico.objects.create(codigo="HD-9876", titulo="Histórico")
        self.ticket = Ticket.con_eliminados.get(pk=historico.pk)

    def test_save_rechaza_cambio_de_identidad(self):
        for campo, valor in (("codigo", "DG-BO-0001"), ("consecutivo_global", 1)):
            with self.subTest(campo=campo):
                ticket = Ticket.con_eliminados.get(pk=self.ticket.pk)
                setattr(ticket, campo, valor)
                with self.assertRaisesRegex(ValueError, "inmutables"):
                    ticket.save()
                with self.assertRaisesRegex(ValueError, "inmutables"):
                    ticket.save(update_fields=[campo])
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.codigo, self.ticket.consecutivo_global), ("HD-9876", None))

    def test_update_y_bulk_update_rechazan_cambio_de_identidad(self):
        for campo, valor in (("codigo", "DG-BO-0001"), ("consecutivo_global", 1)):
            with self.subTest(campo=campo):
                with self.assertRaisesRegex(ValueError, "inmutables"):
                    Ticket.con_eliminados.filter(pk=self.ticket.pk).update(**{campo: valor})
                setattr(self.ticket, campo, valor)
                with self.assertRaisesRegex(ValueError, "inmutables"):
                    Ticket.con_eliminados.bulk_update([self.ticket], [campo])

    def test_actualizar_y_restaurar_no_exigen_consecutivo(self):
        self.ticket.titulo = "Actualizado"
        self.ticket.eliminado_en = timezone.now()
        self.ticket.save(update_fields=["titulo", "eliminado_en"])
        self.ticket.eliminado_en = None
        self.ticket.save(update_fields=["eliminado_en"])
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.titulo, self.ticket.codigo, self.ticket.consecutivo_global),
                         ("Actualizado", "HD-9876", None))

    def test_guardar_instancia_tras_eliminacion_fisica_no_la_reinserta(self):
        from django.db import DatabaseError, transaction

        pk = self.ticket.pk
        Ticket.con_eliminados.filter(pk=pk).delete()
        with self.assertRaises(DatabaseError), transaction.atomic():
            self.ticket.save()
        self.assertFalse(Ticket.con_eliminados.filter(pk=pk).exists())
