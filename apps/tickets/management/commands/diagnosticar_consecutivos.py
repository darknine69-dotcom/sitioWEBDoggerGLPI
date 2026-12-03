"""Inspección previa de códigos históricos; no modifica tickets."""
import re
from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError

from apps.tickets.models import Ticket


class Command(BaseCommand):
    help = "Detecta consecutivos históricos repetidos sin modificar datos."

    def add_arguments(self, parser):
        parser.add_argument("--max-ejemplos", type=int, default=20)

    def handle(self, *args, **options):
        limite = options["max_ejemplos"]
        if not 0 <= limite <= 100:
            raise CommandError("--max-ejemplos debe estar entre 0 y 100")
        encontrados = defaultdict(list)
        total = no_reconocidos = 0
        for pk, codigo in Ticket.con_eliminados.values_list("pk", "codigo").iterator():
            total += 1
            coincidencia = re.fullmatch(r"(?:HD|DG-[A-Z]{2})-(\d+)", codigo or "", re.IGNORECASE)
            if not coincidencia:
                no_reconocidos += 1
                continue
            encontrados[int(coincidencia.group(1))].append(pk)
        duplicados = [(numero, ids) for numero, ids in encontrados.items() if len(ids) > 1]
        duplicados.sort(key=lambda item: item[0])
        self.stdout.write(f"Tickets: {total}")
        self.stdout.write(f"Códigos no reconocidos: {no_reconocidos}")
        self.stdout.write(f"Mayor consecutivo verificable: {max(encontrados, default=0)}")
        self.stdout.write(f"Consecutivos duplicados: {len(duplicados)}")
        for numero, ids in duplicados[:limite]:
            muestra = ', '.join(map(str, sorted(ids)[:20]))
            sufijo = f" (se omitieron {len(ids) - 20} identificadores)" if len(ids) > 20 else ""
            self.stdout.write(f"Consecutivo {numero}: tickets {muestra}{sufijo}")
        if len(duplicados) > limite:
            self.stdout.write(f"Se omitieron {len(duplicados) - limite} grupos; ajuste --max-ejemplos si es necesario.")
