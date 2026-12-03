"""Diagnóstico de solo lectura para ejecutar desde el entorno Python de cPanel.

Ejecutar el archivo desde el proyecto y su entorno virtual. No imprime cadenas
de conexión, credenciales, SQL con valores ni datos personales; tampoco ejecuta
pruebas de carga ni modifica tablas. Los metadatos detallados se habilitan
con DOGGER_DIAGNOSTICO_INDICES=1 y pueden tardar según el servidor y permisos.
"""
import os
import platform
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


def main():
    import django
    django.setup()
    from django.conf import settings
    from django.db import connection
    from django.db.models import Count
    from apps.tickets.models import TareaDiferida, Ticket, TicketAjusteANS, TicketTransicionANS

    print("Diagnóstico de rendimiento: solo lectura")
    print(f"Python: {platform.python_version()}; Django: {django.get_version()}")
    print(f"Motor de base de datos: {connection.vendor}")
    print(f"DEBUG: {settings.DEBUG}")
    print(f"Backend de caché: {settings.CACHES['default']['BACKEND']}")
    print(f"Almacenamiento estático: {settings.STORAGES.get('staticfiles', {}).get('BACKEND', 'predeterminado')}")
    print(f"CPU de este proceso de diagnóstico: {time.process_time():.3f} s (no mide workers Passenger)")
    try:
        import resource
        print(f"Pico RSS de este proceso según getrusage: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss} (unidad depende del sistema)")
    except ImportError:
        print("Pico RSS no disponible mediante resource en este sistema")
    try:
        with connection.cursor() as cursor:
            if connection.vendor == "mysql":
                cursor.execute("SELECT VERSION()")
                print(f"Versión del servidor: {cursor.fetchone()[0]}")
            elif connection.vendor in ("microsoft", "mssql"):
                cursor.execute("SELECT CAST(SERVERPROPERTY('ProductVersion') AS VARCHAR(128))")
                print(f"Versión del servidor: {cursor.fetchone()[0]}")
            else:
                print("Versión del servidor: no consultada para este motor")
            if os.getenv("DOGGER_DIAGNOSTICO_INDICES") != "1":
                print("Metadatos y cola omitidos; usar DOGGER_DIAGNOSTICO_INDICES=1 para habilitarlos")
                return
            tablas = set(connection.introspection.table_names(cursor))
            for modelo in (Ticket, TicketAjusteANS, TicketTransicionANS):
                tabla = modelo._meta.db_table
                if tabla not in tablas:
                    print(f"Tabla no encontrada: {tabla}; comprobar migraciones y base configurada")
                    continue
                try:
                    restricciones = connection.introspection.get_constraints(cursor, tabla)
                    indices = [(nombre, info.get("columns", []), bool(info.get("unique")))
                               for nombre, info in restricciones.items()
                               if info.get("index") or info.get("primary_key") or info.get("unique")]
                    print(f"Índices de {tabla}: {indices}")
                except Exception as exc:
                    print(f"No se pudieron leer índices de {tabla}: {type(exc).__name__}")
            if TareaDiferida._meta.db_table in tablas:
                try:
                    estados = list(TareaDiferida.objects.values("estado").annotate(total=Count("pk")).order_by("estado"))
                    print(f"Cola durable por estado: {estados}")
                except Exception as exc:
                    print(f"No se pudo leer el estado de la cola: {type(exc).__name__}")
            else:
                print("Tabla de cola durable no encontrada; comprobar migraciones")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
