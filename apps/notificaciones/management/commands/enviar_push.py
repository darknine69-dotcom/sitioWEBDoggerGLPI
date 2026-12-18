from django.core.management.base import BaseCommand, CommandError
from apps.notificaciones.push import configuracion, procesar


class Command(BaseCommand):
    help = "Envía avisos pendientes a los dispositivos suscritos."

    def handle(self, *args, **options):
        config = configuracion()
        if not config:
            raise CommandError("Comprueba la clave VAPID P-256 y el contacto del proceso Cron.")
        enviados, errores = procesar(config)
        self.stdout.write(f"Aceptados por proveedor: {enviados}. Errores: {errores}.")
