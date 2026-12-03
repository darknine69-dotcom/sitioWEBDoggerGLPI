"""Datos ficticios para la configuración aislada del manual."""
import os
if os.environ.get("DJANGO_SETTINGS_MODULE") != "scripts.manual_captura_settings":
    raise RuntimeError("Se requiere la configuración aislada del manual")
import django
django.setup()
from apps.accounts.models import Usuario
from apps.tickets.models import Ticket, ZonaObservador, ElementoMiLista

cuentas = {}
for rol in ("admin", "tecnico", "observador", "usuario"):
    cuenta, creada = Usuario.objects.get_or_create(email=f"manual-{rol}@example.invalid", defaults={
        "nombre": f"Cuenta demostración {rol}", "rol": rol, "tour_visto": True,
        "puede_crear_tickets": True, "puede_cerrar_tickets": True,
        "puede_eliminar_tickets": True, "puede_responder_chat": True})
    if creada:
        cuenta.set_unusable_password()
        cuenta.save(update_fields=["password"])
    cuentas[rol] = cuenta
if not Ticket.objects.filter(titulo="Ejemplo: impresora de mostrador").exists():
    from apps.tickets.services.consecutivos import crear_ticket_con_reserva
    ticket = Ticket(titulo="Ejemplo: impresora de mostrador",
        descripcion="Información ficticia para capturas del manual.",
        solicitante_nombre=cuentas["usuario"].nombre,
        solicitante_email=cuentas["usuario"].email,
        solicitante_punto="Punto de prueba", tecnico_asignado=cuentas["tecnico"])
    with crear_ticket_con_reserva(ticket):
        pass
zona, _ = ZonaObservador.objects.get_or_create(observador=cuentas["observador"], nombre="Zona de prueba")
ElementoMiLista.objects.get_or_create(observador=cuentas["observador"], usuario=cuentas["usuario"], defaults={
    "usuario_email": cuentas["usuario"].email, "zona": zona})
print("Datos ficticios creados exclusivamente en la base temporal.")
