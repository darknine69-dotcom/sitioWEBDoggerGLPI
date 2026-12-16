from django.core.management.base import BaseCommand
from apps.tickets.models import TrabajoBackup


class Command(BaseCommand):
    help = 'Agrega una copia a la cola; ejecútala con procesar_backups.'

    def add_arguments(self, parser):
        parser.add_argument('--tipo', required=True, choices=['db', 'media', 'source', 'full', 'completo'])
        parser.add_argument('--nombre', default='')

    def handle(self, *args, **options):
        tipo = 'full' if options['tipo'] == 'completo' else options['tipo']
        trabajo = TrabajoBackup.objects.create(tipo=tipo, nombre=options['nombre'][:100], origen='manual', responsable_nombre='Comando administrativo')
        self.stdout.write(f'Copia {trabajo.pk} en cola. Ejecuta procesar_backups.')
