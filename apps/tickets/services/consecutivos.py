"""Reserva explícita de consecutivos; todavía no conectada a Ticket.save()."""
import unicodedata
from contextlib import contextmanager
from uuid import uuid4
from django.db import connections, transaction

from apps.tickets.models import ReservaConsecutivo, SecuenciaConsecutivo


class ReservaConsecutivoNoDisponible(RuntimeError):
    pass


_CLAVE_EMISION = object()


class _CapacidadInsercion:
    def __init__(self, ticket, reserva, using, *, _clave=None):
        if _clave is not _CLAVE_EMISION:
            raise ValueError("La capacidad solo puede emitirla el servicio")
        self._datos = (ticket, reserva.identidad, reserva.operacion, reserva.consecutivo, ticket.codigo, using)

    def consumir(self, ticket, using):
        datos, self._datos = self._datos, None
        if datos is None or datos[0] is not ticket or datos[3] != ticket.consecutivo_global or datos[4] != ticket.codigo or datos[5] != using:
            raise ValueError("Capacidad de inserción inválida o utilizada")


def crear_reserva_identificada(operacion, *, using="default"):
    """Registra una reserva confirmada antes de la transacción de negocio.

    Un fallo entre la reserva del número y la inserción deja un salto, nunca
    un número reutilizable. La operación debe ser un UUID estable del llamador.
    """
    conexion = connections[using]
    if conexion.in_atomic_block or not conexion.get_autocommit():
        raise ReservaConsecutivoNoDisponible("La reserva identificada requiere autocommit")
    existente = ReservaConsecutivo.objects.using(using).filter(operacion=operacion).first()
    if existente:
        if existente.consumida:
            raise ReservaConsecutivoNoDisponible("La operación ya consumió su reserva")
        return existente
    numero = reservar_consecutivo(using=using)
    from django.db import IntegrityError
    try:
        return ReservaConsecutivo.objects.using(using).create(
            identidad=uuid4(), operacion=operacion, consecutivo=numero,
        )
    except IntegrityError:
        existente = ReservaConsecutivo.objects.using(using).filter(operacion=operacion).first()
        if existente:
            if existente.consumida:
                raise ReservaConsecutivoNoDisponible("La operación ya consumió su reserva")
            return existente
        raise


def consumir_reserva_identificada(identidad, operacion, consecutivo, *, using="default"):
    """Consume una vez, confirmando antes de iniciar la escritura del ticket."""
    conexion = connections[using]
    if conexion.in_atomic_block or not conexion.get_autocommit():
        raise ReservaConsecutivoNoDisponible("El consumo requiere autocommit")
    actualizadas = ReservaConsecutivo.objects.using(using).filter(
        identidad=identidad, operacion=operacion, consecutivo=consecutivo, consumida=False,
    ).update(consumida=True)
    if actualizadas != 1:
        raise ReservaConsecutivoNoDisponible("Reserva inválida o ya consumida")


def _capacidad_de_reserva_consumida(ticket, reserva, *, using):
    if not ticket._state.adding or ticket.pk is not None or ticket.codigo or ticket.consecutivo_global is not None:
        raise ValueError("Se requiere un ticket nuevo sin código ni consecutivo")
    punto = unicodedata.normalize("NFKD", ticket.solicitante_punto or "")
    letras = "".join(c for c in punto.upper() if "A" <= c <= "Z")
    prefijo = letras[:2] if len(letras) >= 2 else "XX"
    ticket.consecutivo_global = reserva.consecutivo
    ticket.codigo = f"DG-{prefijo}-{reserva.consecutivo:04d}"
    return _CapacidadInsercion(ticket, reserva, using, _clave=_CLAVE_EMISION)


def _preparar_ticket_con_reserva_identificada(ticket, *, using="default"):
    """Confirma y consume una reserva antes de la transacción de negocio."""
    if not ticket._state.adding or ticket.pk is not None or ticket.codigo or ticket.consecutivo_global is not None:
        raise ValueError("Se requiere un ticket nuevo sin código ni consecutivo")
    reserva = crear_reserva_identificada(uuid4(), using=using)
    consumir_reserva_identificada(reserva.identidad, reserva.operacion, reserva.consecutivo, using=using)
    return _capacidad_de_reserva_consumida(ticket, reserva, using=using)


class _AltaAdmin:
    """Una reserva consumida antes de que Django Admin abra su transacción."""
    def __init__(self, *, using):
        self.using = using
        reserva = crear_reserva_identificada(uuid4(), using=using)
        consumir_reserva_identificada(reserva.identidad, reserva.operacion, reserva.consecutivo, using=using)
        self._reserva = reserva

    def insertar(self, ticket):
        reserva, self._reserva = self._reserva, None
        if reserva is None:
            raise ValueError("La reserva de administración ya fue utilizada")
        capacidad = _capacidad_de_reserva_consumida(ticket, reserva, using=self.using)
        ticket._insertar_desde_servicio(capacidad, using=self.using)


@contextmanager
def crear_ticket_con_reserva(ticket, *, using="default"):
    """Reserva y consume antes de iniciar la transacción del alta y sus efectos."""
    capacidad = _preparar_ticket_con_reserva_identificada(ticket, using=using)
    with transaction.atomic(using=using):
        ticket._insertar_desde_servicio(capacidad, using=using)
        yield ticket


def reservar_consecutivo(*, using="default"):
    """Confirma una reserva propia; falla cerrado si no puede aislarla."""
    origen = connections[using]
    if origen.vendor == "sqlite":
        if origen.in_atomic_block or not origen.get_autocommit():
            raise ReservaConsecutivoNoDisponible("SQLite requiere reservar antes de iniciar una transacción")
        from django.db.models import F

        with transaction.atomic(using=using):
            actualizado = SecuenciaConsecutivo.objects.using(using).filter(pk=1, ultimo__lt=999999).update(ultimo=F("ultimo") + 1)
            if actualizado != 1:
                raise ReservaConsecutivoNoDisponible("Secuencia ausente o agotada")
            return SecuenciaConsecutivo.objects.using(using).values_list("ultimo", flat=True).get(pk=1)
    if origen.vendor == "mysql":
        independiente = origen.copy(alias=f"{using}_reserva_consecutivo")
        try:
            independiente.set_autocommit(False)
            tabla = independiente.ops.quote_name(SecuenciaConsecutivo._meta.db_table)
            with independiente.cursor() as cursor:
                cursor.execute(f"UPDATE {tabla} SET ultimo = ultimo + 1 WHERE id = %s AND ultimo < %s", [1, 999999])
                if cursor.rowcount != 1:
                    raise ReservaConsecutivoNoDisponible("Secuencia ausente o agotada")
                cursor.execute(f"SELECT ultimo FROM {tabla} WHERE id = %s", [1])
                numero = cursor.fetchone()[0]
            independiente.commit()
            return numero
        except Exception:
            independiente.rollback()
            raise
        finally:
            independiente.close()
    if origen.vendor in ("microsoft", "mssql"):
        with origen.cursor() as cursor:
            cursor.execute("SELECT NEXT VALUE FOR dbo.dogger_ticket_consecutivo")
            return int(cursor.fetchone()[0])
    raise ReservaConsecutivoNoDisponible(f"Reserva independiente aún no implementada para {origen.vendor}")
