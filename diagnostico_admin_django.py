#!/usr/bin/env python3
"""Diagnóstico de solo lectura para ejecutar desde cPanel en la raíz de Dogger."""
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


def main():
    print("DIAGNÓSTICO DE ADMINISTRACIÓN DE DJANGO")
    print("No se modifican permisos ni se ejecutan migraciones.\n")
    comprobaciones = {
        "Sección en ajustes": ("templates/accounts/ajustes.html", "django-access"),
        "Formulario de permisos": ("apps/accounts/views.py", "def gestionar_superusuario"),
        "Estilos de la sección": ("static/css/ajustes-perfil.css", ".django-access-head"),
        "Menú de asignación automática": ("templates/accounts/ajustes.html", "tickets:configuracion_autoasignacion"),
    }
    for nombre, (ruta, texto) in comprobaciones.items():
        archivo = RAIZ / ruta
        try:
            encontrado = texto in archivo.read_text(encoding="utf-8")
        except OSError:
            encontrado = False
        print(f"{nombre}: {'PRESENTE' if encontrado else 'NO ENCONTRADO'}")

    try:
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.db.models import Q
        from django.urls import reverse

        print("Ruta de administrador de Django:", reverse("admin:index"))
        print("Ruta de asignación automática:", reverse("tickets:configuracion_autoasignacion"))
        usuarios = get_user_model().objects.filter(
            Q(rol="admin") | Q(rol_base="admin") | Q(is_superuser=True)
        ).order_by("email").values("email", "rol", "rol_base", "activo", "is_active", "is_staff", "is_superuser")
        print("\nCUENTAS ADMINISTRADORAS O SUPERUSUARIAS:")
        encontrados = False
        for usuario in usuarios:
            encontrados = True
            print("{email} | rol={rol} | rol_base={rol_base} | activo={activo} | is_active={is_active} | is_staff={is_staff} | is_superuser={is_superuser}".format(**usuario))
        if not encontrados:
            print("No se encontraron cuentas administradoras o superusuarias.")
        print("\nLa sección requiere rol actual admin, activo, is_active e is_superuser.")
        print("Para abrir el panel de Django también se requiere is_staff.")
        print("Comparte este resultado solo con una persona de confianza: contiene correos.")
    except Exception as exc:
        print("\nNo se pudo completar la consulta de Django ({}).".format(type(exc).__name__))
        print("Comprueba el entorno virtual y la configuración de la aplicación en cPanel.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
