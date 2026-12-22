from django.core.management.base import BaseCommand, CommandError
from apps.notificaciones.models import DispositivoFCM, Notificacion
from apps.notificaciones.fcm import configuracion, sesion_vigente

class Command(BaseCommand):
    help = 'Prueba un aviso existente en un dispositivo propio; sin --enviar solo valida.'
    def add_arguments(self, parser):
        parser.add_argument('--usuario', type=int, required=True)
        parser.add_argument('--dispositivo', type=int, required=True)
        parser.add_argument('--aviso', type=int, required=True)
        parser.add_argument('--enviar', action='store_true')
    def handle(self, *args, **options):
        reg = DispositivoFCM.objects.filter(pk=options['dispositivo'], usuario_id=options['usuario'], activo=True).first()
        aviso = Notificacion.objects.filter(pk=options['aviso'], usuario_id=options['usuario']).first()
        if not reg or not aviso or not sesion_vigente(reg):
            raise CommandError('Dispositivo, sesion o aviso no disponible para ese usuario.')
        if not options['enviar']:
            self.stdout.write('Validacion local correcta; no se envio ningun mensaje.')
            return
        try:
            app = configuracion()
            if not app:
                raise RuntimeError('FCM no esta habilitado')
            from firebase_admin import messaging
            messaging.send(messaging.Message(token=reg.token, data={
                'evento': str(aviso.pk), 'dogger_aviso': str(aviso.pk), 'canal': 'sistema', 'vinculo':reg.sesion_huella,
            }), app=app)
        except Exception as exc:
            raise CommandError('No se pudo enviar: ' + type(exc).__name__) from exc
        self.stdout.write('Aceptado por Firebase; esto no confirma recepcion en el dispositivo.')
