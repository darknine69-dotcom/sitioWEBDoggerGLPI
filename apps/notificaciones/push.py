"""Web Push: el navegador solo recibe avisos genéricos, nunca datos de tickets."""
import base64
import hashlib
import json
import os
import re
from datetime import timedelta
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.contrib.auth.decorators import login_required
from django.db.models import Exists, OuterRef
from django.db import transaction
from django.http import FileResponse, JsonResponse
from django.templatetags.static import static
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.views.decorators.debug import sensitive_variables

from .models import Notificacion, SuscripcionPush
from .services import _ocultar_recordatorios_anticipados


def configuracion():
    ruta = os.getenv("DOGGER_VAPID_KEY_FILE", "")
    contacto = os.getenv("DOGGER_VAPID_CONTACT", "")
    if not ruta or not re.fullmatch(r"mailto:[^@\s]+@[^@\s]+", contacto):
        return None
    try:
        from py_vapid import Vapid
        with open(ruta, "rb") as archivo:
            llave = serialization.load_pem_private_key(archivo.read(8192), password=None)
        if not isinstance(llave, ec.EllipticCurvePrivateKey) or not isinstance(llave.curve, ec.SECP256R1):
            return None
        clave = Vapid(private_key=llave)
        publica = clave.public_key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        return clave, contacto, base64.urlsafe_b64encode(publica).decode().rstrip("=")
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        return None


def validar(datos):
    url = datos["endpoint"]
    if not isinstance(url, str) or len(url) > 2048 or not url.isascii():
        raise ValueError
    partes = urlsplit(url)
    hosts = {"fcm.googleapis.com", "updates.push.services.mozilla.com",
             "web.push.apple.com"}
    if (partes.scheme != "https" or (partes.netloc not in hosts and not re.fullmatch(r"[a-z0-9-]+\.notify\.windows\.com", partes.netloc))
            or not partes.path.strip("/") or partes.fragment or any(ord(c) <= 32 for c in url)):
        raise ValueError
    keys = {}
    for nombre, tam in (("p256dh", 65), ("auth", 16)):
        valor = datos["keys"][nombre]
        if not re.fullmatch(r"[\w-]{1,90}={0,2}", valor, re.ASCII):
            raise ValueError
        raw = base64.urlsafe_b64decode(valor + "===")
        if len(raw) != tam:
            raise ValueError
        if nombre == "p256dh":
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
        keys[nombre] = valor
    return {"endpoint": url, "keys": keys}


@never_cache
@login_required
@require_POST
@sensitive_variables()
def suscripcion(request):
    if not (request.user.is_active and request.user.activo):
        return JsonResponse({}, status=403)
    if request.content_type != "application/json" or int(request.META.get("CONTENT_LENGTH") or 0) > 4096 or len(request.body) > 4096:
        return JsonResponse({}, status=400)
    try:
        payload = json.loads(request.body)
        accion = payload["accion"]
        datos = payload.get("datos")
        propias = SuscripcionPush.objects.filter(usuario=request.user)
        if datos:
            datos = validar(datos)
            huella = hashlib.sha256(datos["endpoint"].encode()).hexdigest()
            actual = propias.filter(huella=huella)
        if accion == "baja" and datos:
            actual.delete()
            return JsonResponse({"activo": False})
        config = configuracion()
        if accion == "estado":
            return JsonResponse({"clave": config[2] if config else None,
                                 "activo": bool(datos and actual.exists())})
        if accion != "alta" or not datos or not config:
            return JsonResponse({}, status=400)
    except (ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({}, status=400)
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        if not actual.exists() and propias.count() >= 10:
            return JsonResponse({}, status=429)
        ultimo = Notificacion.objects.filter(usuario=request.user).order_by("-pk").values_list("pk", flat=True).first()
        registro, nuevo = SuscripcionPush.objects.get_or_create(
            huella=huella, defaults={"usuario": request.user, "datos": datos, "ultimo": ultimo or 0})
        if not nuevo and (registro.usuario_id != request.user.pk or registro.datos != datos):
            return JsonResponse({}, status=409)
    return JsonResponse({"activo": True})


def worker(request):
    from pathlib import Path
    return FileResponse(open(Path(__file__).with_name("worker.js"), "rb"),
                        content_type="application/javascript", headers={"Cache-Control": "no-cache"})


def manifest(request):
    return JsonResponse({"name": "Dogger Mesa de Ayuda TI", "short_name": "Dogger",
                         "start_url": "/", "scope": "/", "display": "standalone",
                         "theme_color": "#a11b12", "background_color": "#ffffff",
                         "icons": [{"src": static("images/dogger-logo.svg"), "sizes": "any",
                                    "type": "image/svg+xml"}]}, content_type="application/manifest+json")


@sensitive_variables()
def enviar(registro, config, aviso_id):
    import requests
    from pywebpush import webpush

    class SinRedireccion(requests.Session):
        def post(self, url, **kwargs):
            return super().post(url, allow_redirects=False, **kwargs)

    with SinRedireccion() as sesion:
        respuesta = webpush(subscription_info=validar(registro.datos), data=json.dumps({"aviso": aviso_id}),
                            vapid_private_key=config[0], vapid_claims={"sub": config[1]},
                            requests_session=sesion, timeout=8, ttl=1800)
        if not 200 <= respuesta.status_code < 300:
            raise ValueError


def procesar(config, limite=100):
    ahora = timezone.now()
    novedades = Notificacion.objects.filter(
        usuario_id=OuterRef("usuario_id"), pk__gt=OuterRef("ultimo"),
        leida=False, archivada_en__isnull=True, creada_en__gte=ahora-timedelta(hours=24))
    pendientes = SuscripcionPush.objects.filter(
        Exists(novedades),
        disponible__lte=ahora, usuario__activo=True, usuario__is_active=True
    ).order_by("disponible", "pk")
    enviados = errores = 0
    for reg in list(pendientes[:limite]):
        avisos = Notificacion.objects.filter(usuario_id=reg.usuario_id, pk__gt=reg.ultimo,
            leida=False, archivada_en__isnull=True, creada_en__gte=ahora-timedelta(hours=24))
        ultimo = _ocultar_recordatorios_anticipados(avisos).order_by("-pk").values_list("pk", flat=True).first()
        fila = SuscripcionPush.objects.filter(pk=reg.pk, disponible=reg.disponible, ultimo=reg.ultimo)
        if not ultimo:
            fila.update(disponible=ahora)
            continue
        reserva = timezone.now() + timedelta(minutes=2)
        if not fila.update(disponible=reserva):
            continue
        fila = SuscripcionPush.objects.filter(pk=reg.pk, disponible=reserva)
        try:
            enviar(reg, config, ultimo)
        except Exception as exc:
            errores += 1
            if getattr(getattr(exc, "response", None), "status_code", None) in (404, 410):
                fila.delete()
            else:
                fila.update(fallos=min(10, reg.fallos+1),
                            disponible=ahora+timedelta(minutes=min(60, 2**reg.fallos)))
        else:
            fila.update(ultimo=ultimo, disponible=ahora, fallos=0)
            enviados += 1
    return enviados, errores
