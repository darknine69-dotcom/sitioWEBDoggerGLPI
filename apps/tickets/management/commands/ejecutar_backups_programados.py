from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from apps.tickets.models import ProgramaBackup, TrabajoBackup
from apps.tickets.services.backups import directorio_privado


class Command(BaseCommand):
    help = 'Encola las copias programadas una vez por fecha local.'

    def handle(self, *args, **options):
        if ProgramaBackup.objects.filter(habilitado=True, destino="hosting").exists():
            directorio_privado()
        ahora = timezone.localtime()
        hoy = ahora.date()
        with transaction.atomic():
            for programa in ProgramaBackup.objects.select_for_update().filter(habilitado=True):
                corresponde = programa.frecuencia == 'diaria' or (programa.frecuencia == 'semanal' and hoy.weekday() == programa.dia_semana) or (programa.frecuencia == 'mensual' and hoy.day == programa.dia_mes)
                if not corresponde or ahora.time().replace(tzinfo=None) < programa.hora or programa.ultima_programacion == hoy:
                    continue
                if ProgramaBackup.objects.filter(pk=programa.pk).exclude(ultima_programacion=hoy).update(ultima_programacion=hoy) != 1:
                    continue
                trabajo = TrabajoBackup.objects.create(zip_protegido=programa.destino == 'windows', destino=programa.destino, tipo=programa.tipo, origen='automatico', responsable_nombre='Sistema')
                self.stdout.write(f'Copia programada {trabajo.pk} en cola.')
