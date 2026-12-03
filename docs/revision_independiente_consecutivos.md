# Código para revisión independiente

Extracto literal de models.py: gestores, Ticket.save y generador.
```python
class TicketQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if {"codigo", "consecutivo_global"}.intersection(kwargs):
            raise ValueError("El cÃ³digo y el consecutivo de un ticket son inmutables.")
        protegidos = {"estado", "fecha_resolucion", "fecha_cierre", "ans_inicio_original",
                      "ans_limite_original", "ans_duracion_original", "ans_prioridad_original",
                      "ans_categoria_original", "ans_categoria_original_id", "ans_fuente_original",
                      "ans_verificacion", "ans_version_ajuste"}
        if protegidos.intersection(kwargs):
            raise ValueError("Los campos protegidos requieren el servicio transaccional ANS.")
        return super().update(**kwargs)

    def _actualizar_estado_ans(self, estado):
        """Uso interno: el servicio debe registrar el evento en la misma transacciÃ³n."""
        return super().update(estado=estado)

    def _reservar_version_ajuste(self, version):
        return super().update(ans_version_ajuste=version)

    def _establecer_instantanea_inicial(self, valores):
        if set(valores) != {"ans_inicio_original", "ans_limite_original", "ans_duracion_original",
                            "ans_prioridad_original", "ans_categoria_original", "ans_categoria_original_id",
                            "ans_fuente_original", "ans_verificacion"}:
            raise ValueError("InstantÃ¡nea inicial incompleta")
        return super(TicketQuerySet, self.filter(ans_limite_original__isnull=True)).update(**valores)

    def bulk_create(self, objs, *args, **kwargs):
        # Django omite save() en bulk_create: no permitir tickets sin plazo.
        raise NotImplementedError("Crea los tickets individualmente para conservar su ANS.")


class TicketActivosManager(models.Manager.from_queryset(TicketQuerySet)):
    """Por defecto NO se ven los tickets enviados a la papelera.

    Todas las vistas, el dashboard, los reportes y la sincronizaciÃ³n con GLPI
    usan `Ticket.objects`, asÃ­ que un ticket eliminado no se cuela en ningÃºn
    listado ni en los KPI. Para la papelera estÃ¡ `Ticket.con_eliminados`.
    """

    def get_queryset(self):
        return super().get_queryset().filter(eliminado_en__isnull=True)


class TicketConEliminadosManager(models.Manager.from_queryset(TicketQuerySet)):
    """Acceso sin filtrar, para la papelera y las grÃ¡ficas "eliminadas"."""


    def save(self, *args, **kwargs):
        nuevo = self._state.adding
        if not nuevo:
            # No permitir que Django convierta una actualizaciÃ³n sin fila en
            # una inserciÃ³n: podrÃ­a resucitar un consecutivo ya utilizado.
            if kwargs.get("force_insert"):
                raise ValueError("Un ticket existente no puede insertarse nuevamente.")
            kwargs["force_update"] = True
            campos = kwargs.get("update_fields")
            identidad = {"codigo", "consecutivo_global"}
            a_comprobar = identidad if campos is None else identidad.intersection(campos)
            a_comprobar -= self.get_deferred_fields()
            if self.pk and a_comprobar:
                anterior_identidad = type(self).con_eliminados.using(
                    kwargs.get("using") or self._state.db
                ).filter(pk=self.pk).values(*a_comprobar).first()
                if anterior_identidad and any(
                    getattr(self, nombre) != anterior_identidad[nombre] for nombre in a_comprobar
                ):
                    raise ValueError("El cÃ³digo y el consecutivo de un ticket son inmutables.")
            protegidos = {"estado", "fecha_resolucion", "fecha_cierre", "ans_inicio_original",
                          "ans_limite_original", "ans_duracion_original", "ans_prioridad_original",
                          "ans_categoria_original", "ans_categoria_original_id", "ans_fuente_original",
                          "ans_verificacion", "ans_version_ajuste"}
            a_revisar = protegidos if campos is None else protegidos.intersection(campos)
            a_revisar -= self.get_deferred_fields()
            if self.pk and a_revisar:
                anterior = type(self).con_eliminados.using(kwargs.get("using") or self._state.db).filter(pk=self.pk).values(*a_revisar).first()
                if anterior:
                    cambios = {nombre for nombre in a_revisar if getattr(self, nombre) != anterior[nombre]}
                    instantaneas = cambios - {"estado", "fecha_resolucion", "fecha_cierre"}
                    if instantaneas:
                        raise ValueError("La instantÃ¡nea ANS no puede modificarse mediante save().")
                    if cambios and not getattr(self, "_ans_transicion_autorizada", False):
                        raise ValueError("Los cambios de estado o fechas de cierre requieren el servicio ANS.")
            return self._guardar_compatibilidad(*args, **kwargs)
        with transaction.atomic(using=kwargs.get("using")):
            self._guardar_compatibilidad(*args, **kwargs)
            if self.fecha_creacion and self.ans_limite_original is None:
                categoria = self.categoria if self.categoria_id else None
                horas = (categoria.ans_horas if categoria and categoria.ans_horas
                         else horas_por_prioridad(self.prioridad))
                valores = {
                    "ans_inicio_original": self.fecha_creacion,
                    "ans_limite_original": self.fecha_creacion + timedelta(hours=horas),
                    "ans_duracion_original": horas,
                    "ans_prioridad_original": self.prioridad,
                    "ans_categoria_original": str(categoria) if categoria else None,
                    "ans_categoria_original_id": self.categoria_id,
                    "ans_fuente_original": "categoria" if categoria and categoria.ans_horas else "prioridad",
                    "ans_verificacion": "verificado",
                }
                type(self).con_eliminados.using(self._state.db).filter(pk=self.pk)._establecer_instantanea_inicial(valores)
                for nombre, valor in valores.items():
                    setattr(self, nombre, valor)

    def _guardar_compatibilidad(self, *args, **kwargs):
        campos = kwargs.get("update_fields")
        if campos is None or "tecnico_asignado" in campos or "tecnico_asignado_id" in campos:
            anterior = None
            if self.pk:
                anterior = type(self).con_eliminados.filter(pk=self.pk).values_list("tecnico_asignado_id", flat=True).first()
            if anterior != self.tecnico_asignado_id:
                self.fecha_asignacion_tecnico = timezone.now() if self.tecnico_asignado_id else None
                if campos is not None:
                    kwargs["update_fields"] = set(campos) | {"fecha_asignacion_tecnico"}
        codigo_generado = not self.codigo
        if codigo_generado:
            self.codigo = self._generar_codigo()
        if self._state.adding or getattr(self, "_ans_transicion_autorizada", False):
            if self.estado in (self.Estado.RESUELTO, self.Estado.CERRADO) and not self.fecha_cierre:
                self.fecha_cierre = timezone.now()
            if self.estado in (self.Estado.ABIERTO, self.Estado.EN_PROGRESO):
                self.fecha_cierre = None
                self.fecha_resolucion = None
            if self.estado == self.Estado.RESUELTO and not self.fecha_resolucion:
                self.fecha_resolucion = timezone.now()
        try:
            with transaction.atomic(using=kwargs.get("using")):
                super().save(*args, **kwargs)
        except IntegrityError:
            es_insert = not self.pk or kwargs.get("force_insert")
            if es_insert and codigo_generado and type(self).con_eliminados.filter(codigo=self.codigo).exists():
                # ColisiÃ³n de cÃ³digo (p. ej. por concurrencia o porque otro
                # ticket usa el cÃ³digo): se avanza hasta encontrar uno libre.
                for _ in range(20):
                    self.codigo = self._generar_codigo()
                    kwargs["force_insert"] = True
                    try:
                        with transaction.atomic(using=kwargs.get("using")):
                            super().save(*args, **kwargs)
                        break
                    except IntegrityError:
                        if not type(self).con_eliminados.filter(codigo=self.codigo).exists():
                            raise
                        continue
                else:
                    raise
            else:
                raise

    def _generar_codigo(self):
        """CÃ³digo DG con iniciales del punto y consecutivo del historial completo."""
        punto = unicodedata.normalize("NFKD", self.solicitante_punto or "")
        letras = "".join(c for c in punto.upper() if "A" <= c <= "Z")
        iniciales = letras[:2] if len(letras) >= 2 else "XX"
        historico = type(self).con_eliminados.all()
        mayor = 0
        cantidad = 0
        for codigo in historico.values_list("codigo", flat=True).iterator():
            cantidad += 1
            match = re.fullmatch(r"(?:HD|DG-[A-Z]{2})-(\d+)", codigo or "", re.IGNORECASE)
            if match:
                mayor = max(mayor, int(match.group(1)))
        numero = max(mayor + 1, cantidad + 1)
        if numero > 999999:
            raise ValueError("El consecutivo de tickets superÃ³ la capacidad del cÃ³digo.")
        return f"DG-{iniciales}-{numero:04d}"

    @property
    def adjuntos_pendientes_glpi(self) -> bool:
```

Servicio de reservas completo:
```python
"""Reserva explÃ­cita de consecutivos; todavÃ­a no conectada a Ticket.save()."""
import unicodedata
from contextlib import contextmanager
from uuid import uuid4
from django.db import connections, transaction

from apps.tickets.models import ReservaConsecutivo, SecuenciaConsecutivo


class ReservaConsecutivoNoDisponible(RuntimeError):
    pass


def crear_reserva_identificada(operacion, *, using="default"):
    """Registra una reserva confirmada antes de la transacciÃ³n de negocio.

    Un fallo entre la reserva del nÃºmero y la inserciÃ³n deja un salto, nunca
    un nÃºmero reutilizable. La operaciÃ³n debe ser un UUID estable del llamador.
    """
    conexion = connections[using]
    if conexion.in_atomic_block or not conexion.get_autocommit():
        raise ReservaConsecutivoNoDisponible("La reserva identificada requiere autocommit")
    existente = ReservaConsecutivo.objects.using(using).filter(operacion=operacion).first()
    if existente:
        if existente.consumida:
            raise ReservaConsecutivoNoDisponible("La operaciÃ³n ya consumiÃ³ su reserva")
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
                raise ReservaConsecutivoNoDisponible("La operaciÃ³n ya consumiÃ³ su reserva")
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
        raise ReservaConsecutivoNoDisponible("Reserva invÃ¡lida o ya consumida")


def preparar_ticket_con_reserva_identificada(ticket, *, using="default"):
    """Confirma y consume una reserva antes de la transacciÃ³n de negocio."""
    if not ticket._state.adding or ticket.codigo or ticket.consecutivo_global is not None:
        raise ValueError("Se requiere un ticket nuevo sin cÃ³digo ni consecutivo")
    reserva = crear_reserva_identificada(uuid4(), using=using)
    consumir_reserva_identificada(reserva.identidad, reserva.operacion, reserva.consecutivo, using=using)
    punto = unicodedata.normalize("NFKD", ticket.solicitante_punto or "")
    letras = "".join(c for c in punto.upper() if "A" <= c <= "Z")
    prefijo = letras[:2] if len(letras) >= 2 else "XX"
    ticket.consecutivo_global = reserva.consecutivo
    ticket.codigo = f"DG-{prefijo}-{reserva.consecutivo:04d}"


@contextmanager
def crear_ticket_con_reserva(ticket, *, using="default"):
    """Reserva y consume antes de iniciar la transacciÃ³n del alta y sus efectos."""
    preparar_ticket_con_reserva_identificada(ticket, using=using)
    with transaction.atomic(using=using):
        ticket.save(using=using, force_insert=True)
        yield ticket


def preparar_codigo_ticket(ticket, *, using="default"):
    """Reserva antes del alta; el nÃºmero queda consumido si luego falla el guardado."""
    if not ticket._state.adding or ticket.codigo or ticket.consecutivo_global is not None:
        raise ValueError("Se requiere un ticket nuevo sin cÃ³digo ni consecutivo")
    numero = reservar_consecutivo(using=using)
    punto = unicodedata.normalize("NFKD", ticket.solicitante_punto or "")
    letras = "".join(c for c in punto.upper() if "A" <= c <= "Z")
    iniciales = letras[:2] if len(letras) >= 2 else "XX"
    ticket.consecutivo_global = numero
    ticket.codigo = f"DG-{iniciales}-{numero:04d}"
    return ticket.codigo


def preparar_ticket_con_reserva(ticket, *, using="default"):
    """Prepara un alta y rechaza resultados incompletos de la reserva."""
    preparar_codigo_ticket(ticket, using=using)
    if not ticket.codigo or not isinstance(ticket.consecutivo_global, int) or not 1 <= ticket.consecutivo_global <= 999999:
        raise RuntimeError("La reserva no proporcionÃ³ cÃ³digo y consecutivo")


def reservar_consecutivo(*, using="default"):
    """Confirma una reserva propia; falla cerrado si no puede aislarla."""
    origen = connections[using]
    if origen.vendor == "sqlite":
        if origen.in_atomic_block or not origen.get_autocommit():
            raise ReservaConsecutivoNoDisponible("SQLite requiere reservar antes de iniciar una transacciÃ³n")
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
    raise ReservaConsecutivoNoDisponible(f"Reserva independiente aÃºn no implementada para {origen.vendor}")
```

Servicio de creación por lotes:
```python
def crear_tickets_ans(tickets):
    """Alternativa atÃ³mica a bulk_create: conserva save e instantÃ¡neas ANS."""
    from .autoasignacion_transaccional import coordinacion_asignacion
    from .consecutivos import preparar_ticket_con_reserva_identificada

    tickets = list(tickets)
    if any(not ticket._state.adding for ticket in tickets):
        raise ValueError("Todos los tickets deben ser nuevos")
    if len({id(ticket) for ticket in tickets}) != len(tickets):
        raise ValueError("El lote no puede contener el mismo ticket mÃ¡s de una vez")
    if any(ticket.codigo or ticket.consecutivo_global is not None for ticket in tickets):
        raise ValueError("Los tickets del lote no deben tener cÃ³digo ni consecutivo")
    for ticket in tickets:
        preparar_ticket_con_reserva_identificada(ticket)
    creados = []
    with coordinacion_asignacion():
        for ticket in tickets:
            ticket.save(force_insert=True)
            creados.append(ticket)
    return creados


```
