"""Procesa la cola durable mediante un worker supervisado."""
import time

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from django.utils import timezone

from apps.tickets.models import TareaDiferida
from apps.tickets.services.cola_durable import procesar_una, tareas_estancadas


class Command(BaseCommand):
    help = "Procesa tareas persistentes de correo y GLPI sin reenviar resultados inciertos."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Mantener el worker activo.")
        parser.add_argument("--intervalo", type=int, default=5, help="Segundos entre sondeos cuando no hay tareas.")
        parser.add_argument("--max-tareas", type=int, default=1, help="Máximo de tareas por ejecución puntual (1 a 100).")
        parser.add_argument("--limite-segundos", type=int, default=50, help="No iniciar otra tarea después de este tiempo (1 a 3600 s).")
        parser.add_argument("--estado", action="store_true", help="Mostrar contadores sin datos sensibles.")
        parser.add_argument("--reintentar", type=int, metavar="ID", help="Reencolar una tarea revisada manualmente.")
        parser.add_argument("--marcar-estancada", type=int, metavar="ID", help="Marcar para revisión una tarea reservada hace más de 10 minutos.")
        parser.add_argument("--confirmar", action="store_true", help="Confirma que se verificó el destino antes de reintentar.")

    def handle(self, *args, **options):
        if options["estado"]:
            totales = dict(TareaDiferida.objects.values_list("estado").annotate(total=Count("pk")))
            for estado, etiqueta in TareaDiferida.Estado.choices:
                self.stdout.write(f"{etiqueta}: {totales.get(estado, 0)}")
            self.stdout.write(f"Reservadas hace más de 10 min: {tareas_estancadas().count()}")
            return
        if options["marcar_estancada"] is not None:
            if not options["confirmar"]:
                raise CommandError("Detén el worker implicado y usa --confirmar antes de marcarla.")
            actualizadas = tareas_estancadas().filter(pk=options["marcar_estancada"]).update(
                estado=TareaDiferida.Estado.REVISAR, ultimo_error="Reserva interrumpida", actualizado_en=timezone.now(),
            )
            if not actualizadas:
                raise CommandError("La tarea no existe o no lleva suficiente tiempo reservada.")
            self.stdout.write("Tarea marcada para revisar; no se reenviará automáticamente.")
            return
        if options["reintentar"] is not None:
            if not options["confirmar"]:
                raise CommandError("Verifica la entrega externa y usa --confirmar para evitar duplicados.")
            actualizadas = TareaDiferida.objects.filter(
                pk=options["reintentar"], estado__in=[TareaDiferida.Estado.REVISAR, TareaDiferida.Estado.FALLIDA]
            ).exclude(datos="").update(estado=TareaDiferida.Estado.PENDIENTE, disponible_en=timezone.now(), reservado_en=None, ultimo_error="", actualizado_en=timezone.now())
            if not actualizadas:
                raise CommandError("La tarea no existe o no está pendiente de revisión.")
            self.stdout.write("Tarea reencolada; puede volver a entregarse.")
            return
        intervalo = max(1, min(options["intervalo"], 60))
        if not 1 <= options["max_tareas"] <= 100 or not 1 <= options["limite_segundos"] <= 3600:
            raise CommandError("Los límites deben estar entre 1 y 100 tareas y entre 1 y 3600 segundos.")
        if options["loop"] and options["max_tareas"] != 1:
            raise CommandError("--max-tareas solo se usa en ejecuciones puntuales, no con --loop.")
        inicio = time.monotonic()
        procesadas = 0
        while True:
            pk = procesar_una()
            if not options["loop"]:
                if pk is None:
                    if not procesadas:
                        self.stdout.write("Sin tareas pendientes.")
                    return
                procesadas += 1
                self.stdout.write(f"Tarea procesada: {pk}")
                if procesadas >= options["max_tareas"] or time.monotonic() - inicio >= options["limite_segundos"]:
                    return
                continue
            if pk is None:
                time.sleep(intervalo)
