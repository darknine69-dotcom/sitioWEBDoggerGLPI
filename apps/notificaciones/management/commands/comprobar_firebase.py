from django.core.management.base import BaseCommand, CommandError
from apps.notificaciones.fcm import configuracion

class Command(BaseCommand):
    help = 'Comprueba configuracion FCM sin enviar notificaciones ni mostrar credenciales.'
    def handle(self, *args, **options):
        try:
            app = configuracion()
        except Exception as exc:
            raise CommandError('No se pudo inicializar Firebase: ' + type(exc).__name__) from exc
        if app is None:
            self.stdout.write('FCM desactivado o proyecto no configurado.')
            return
        self.stdout.write('FCM inicializado. Esto no confirma conectividad ni entrega.')
