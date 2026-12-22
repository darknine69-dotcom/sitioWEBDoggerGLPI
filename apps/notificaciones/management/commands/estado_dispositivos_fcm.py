from django.core.management.base import BaseCommand
from apps.notificaciones.models import DispositivoFCM

class Command(BaseCommand):
    help = 'Resume dispositivos FCM sin mostrar tokens ni datos sensibles.'
    def handle(self, *args, **options):
        base = DispositivoFCM.objects.all()
        self.stdout.write('Registrados: %s; activos: %s; inactivos: %s; con errores: %s.' % (
            base.count(), base.filter(activo=True).count(), base.filter(activo=False).count(), base.filter(fallos__gt=0).count()))
