from django.core.management.base import BaseCommand, CommandError
from apps.notificaciones.fcm import procesar

class Command(BaseCommand):
    help = "Procesa avisos nativos Android pendientes sin bloquear peticiones web."
    def handle(self, *args, **options):
        try:
            aceptados, errores = procesar()
        except RuntimeError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Aceptados por Firebase: {aceptados}; errores: {errores}.")
