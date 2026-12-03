"""Utilidades de prueba que emplean la misma ruta de alta que la aplicación."""
from apps.tickets.models import Ticket
from apps.tickets.services.consecutivos import crear_ticket_con_reserva


def crear_ticket_prueba(**datos):
    ticket = Ticket(**datos)
    with crear_ticket_con_reserva(ticket):
        pass
    return ticket
