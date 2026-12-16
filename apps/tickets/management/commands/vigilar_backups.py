"""Alertas internas sobre almacenamiento y copias fuera del período esperado."""
import shutil
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.urls import reverse
from django.utils import timezone
from apps.notificaciones.models import Notificacion
from apps.notificaciones.services import crear
from apps.tickets.models import ProgramaBackup, TrabajoBackup
from apps.tickets.views_backups import _directorio


class Command(BaseCommand):
    help = 'Registra avisos internos de almacenamiento y copias programadas atrasadas.'

    def handle(self, *args, **options):
        avisos = []
        carpeta = _directorio()
        programas = list(ProgramaBackup.objects.filter(habilitado=True, notificar_error=True))
        if any(p.destino == 'hosting' for p in programas) and not carpeta:
            avisos.append(('almacenamiento', 'Almacenamiento de backups no disponible', 'No se puede acceder al almacenamiento privado configurado.'))
        elif carpeta and shutil.disk_usage(carpeta).free < 100 * 1024**2:
            avisos.append(('espacio', 'Espacio insuficiente para backups', 'El almacenamiento tiene menos de 100 MiB libres.'))
        for programa in programas:
            if not programa.ultima_programacion:
                continue
            ultimo = TrabajoBackup.objects.filter(destino=programa.destino, tipo=programa.tipo, origen='automatico', operacion='generar', estado='completado').order_by('-finalizado').first()
            horas = {'diaria': 36, 'semanal': 8*24, 'mensual': 32*24}.get(programa.frecuencia, 36)
            # Sin historial no se inventa una fecha de última copia; se informa.
            if not ultimo or not ultimo.finalizado or ultimo.finalizado < timezone.now() - timedelta(hours=horas):
                avisos.append((f'atraso:{programa.tipo}', 'Backup programado pendiente', f'No hay una copia automática reciente de {programa.get_tipo_display()}.'))
        for codigo, titulo, mensaje in avisos:
            for admin in get_user_model().objects.filter(rol='admin', activo=True, is_active=True):
                crear(admin, Notificacion.Tipo.SISTEMA, titulo, mensaje, url=reverse('tickets:backups'), clave=f'backup-alerta:{codigo}:{timezone.localdate().isoformat()}')
            self.stdout.write(titulo)
