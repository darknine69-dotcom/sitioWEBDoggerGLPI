"""Capturas de vistas reales con sesiones de demostración en localhost."""
import os
from pathlib import Path
if os.environ.get("DJANGO_SETTINGS_MODULE") != "scripts.manual_captura_settings":
    raise RuntimeError("Solo se permite la configuración de capturas aislada")
import django
django.setup()
from django.test import Client
from apps.accounts.models import Usuario
from playwright.sync_api import sync_playwright

DESTINO = Path(os.environ["DOGGER_CAPTURAS_TEMP"]) / "capturas"
DESTINO.mkdir(exist_ok=True)
VISTAS = {
    "admin": [("panel", "/panel/"), ("tickets", "/panel/tickets/"), ("crear", "/tickets/nuevo/"), ("detalle", "/panel/tickets/1/"), ("accesos", "/panel/usuarios/"), ("categorias", "/categorias/"), ("monitoreo", "/panel/monitoreo/"), ("reportes", "/reportes/"), ("papelera", "/panel/papelera/"), ("calendario", "/programador/"), ("notificaciones", "/notificaciones/"), ("ayuda", "/cuenta/ajustes/")],
    "tecnico": [("panel", "/panel/tecnico/"), ("tickets", "/panel/tickets/"), ("detalle", "/panel/tickets/1/"), ("monitoreo", "/panel/tecnico/monitoreo/"), ("historial", "/panel/tecnico/historial/"), ("calendario", "/programador/"), ("notificaciones", "/notificaciones/"), ("ayuda", "/cuenta/ajustes/")],
    "observador": [("monitoreo", "/observador/monitoreo/"), ("usuarios", "/observador/usuarios/"), ("lista", "/observador/mi-lista/"), ("zonas", "/observador/zonas/"), ("zona", "/observador/zonas/1/"), ("notificaciones", "/notificaciones/"), ("ayuda", "/cuenta/ajustes/")],
    "usuario": [("panel", "/mi-panel/"), ("crear", "/tickets/nuevo/"), ("detalle", "/mi-panel/tickets/1/"), ("categorias", "/categorias-publico/"), ("papelera", "/mi-panel/papelera/"), ("notificaciones", "/notificaciones/"), ("ayuda", "/cuenta/ajustes/")],
}
sesiones = {}
for rol in VISTAS:
    cliente = Client()
    cliente.force_login(Usuario.objects.get(email=f"manual-{rol}@example.invalid"))
    sesiones[rol] = cliente.cookies["sessionid"].value

with sync_playwright() as playwright:
    navegador = playwright.chromium.launch(headless=True)
    for rol, vistas in VISTAS.items():
        contexto = navegador.new_context(viewport={"width": 1440, "height": 900})
        contexto.add_cookies([{"name": "sessionid", "value": sesiones[rol], "url": "http://127.0.0.1:8765"}])
        pagina = contexto.new_page()
        for nombre, ruta in vistas:
            try:
                respuesta = pagina.goto("http://127.0.0.1:8765" + ruta, wait_until="commit", timeout=30000)
                pagina.locator("body").wait_for(timeout=30000)
                pagina.wait_for_timeout(700)
                if respuesta.status != 200 or "/login" in pagina.url:
                    print(f"{rol}/{nombre}: HTTP {respuesta.status}, no capturada", flush=True)
                    continue
                for _ in range(4):
                    cerrar = pagina.locator(".notif-popup[open] .notif-popup-x")
                    if not cerrar.count():
                        break
                    cerrar.first.click(timeout=2000)
                pagina.screenshot(path=str(DESTINO / f"{rol}-{nombre}.png"), animations="disabled")
                print(f"{rol}/{nombre}: capturada", flush=True)
                if rol == "admin" and nombre == "accesos":
                    boton = pagina.locator('[data-open-modal="#modal-usuario"][data-new-user]')
                    if boton.count():
                        boton.first.click(timeout=5000)
                        pagina.locator("#modal-usuario").screenshot(path=str(DESTINO / "admin-modal-nueva-cuenta.png"), animations="disabled")
                        print("admin/modal-nueva-cuenta: capturada", flush=True)
            except Exception as exc:
                print(f"{rol}/{nombre}: {type(exc).__name__}", flush=True)
        contexto.close()
    navegador.close()
