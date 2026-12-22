"""Registro y entrega FCM: no acepta identidades indicadas por el cliente."""
import hashlib
import json
import os
import time
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import DispositivoFCM, Notificacion, OperacionFCM, EjecucionFCM
from .services import _ocultar_recordatorios_anticipados


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def dispositivo(request):
    if not (request.user.is_active and request.user.activo):
        return JsonResponse({"ok": False}, status=403)
    if request.method == "GET":
        return JsonResponse({"csrf": get_token(request), "user": request.user.pk})
    if request.content_type != "application/json" or len(request.body) > 4096:
        return JsonResponse({"ok": False}, status=400)
    try:
        data = json.loads(request.body)
        token = data.get("token")
        if not isinstance(token, str) or not 20 <= len(token) <= 2048 or not token.isascii() or any(ord(c) <= 32 for c in token):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({"ok": False}, status=400)
    huella = hashlib.sha256(token.encode()).hexdigest()
    if data.get("accion") == "baja":
        DispositivoFCM.objects.filter(usuario=request.user, huella=huella).update(activo=False, ultima_actividad=timezone.now())
        return JsonResponse({"ok": True, "activo": False})
    if data.get("accion", "alta") != "alta":
        return JsonResponse({"ok": False}, status=400)
    if not request.session.session_key:
        return JsonResponse({"ok": False}, status=403)
    try:
        with transaction.atomic():
            from django.contrib.auth import get_user_model
            get_user_model().objects.select_for_update().get(pk=request.user.pk)
            reg = DispositivoFCM.objects.select_for_update().filter(huella=huella).first()
            if reg and reg.usuario_id != request.user.pk:
                if reg.activo:
                    return JsonResponse({"ok": False}, status=409)
                reg.usuario = request.user
                reg.ultimo_aviso = Notificacion.objects.filter(usuario=request.user).order_by('-pk').values_list('pk', flat=True).first() or 0
            if not reg:
                if DispositivoFCM.objects.filter(usuario=request.user, activo=True).count() >= 10:
                    return JsonResponse({"ok": False}, status=429)
                ultimo = Notificacion.objects.filter(usuario=request.user).order_by('-pk').values_list('pk', flat=True).first() or 0
                reg = DispositivoFCM(usuario=request.user, huella=huella, token=token, ultimo_aviso=ultimo)
            instalacion = data.get("instalacion", "")
            if isinstance(instalacion, str) and 16 <= len(instalacion) <= 64 and instalacion.isascii():
                anteriores = DispositivoFCM.objects.select_for_update().filter(usuario=request.user, instalacion=instalacion, activo=True).exclude(huella=huella)
                previo = anteriores.order_by('-ultimo_aviso').first()
                if previo and reg._state.adding:
                    reg.ultimo_aviso = previo.ultimo_aviso
                anteriores.update(activo=False)
            reg.activo = True
            reg.sesion_huella = hashlib.sha256((request.session.session_key or '').encode()).hexdigest()
            reg.ultima_actividad = timezone.now()
            for campo in ('instalacion', 'modelo', 'version_android', 'version_app'):
                valor = data.get(campo, '')
                if isinstance(valor, str): setattr(reg, campo, valor[:DispositivoFCM._meta.get_field(campo).max_length])
            reg.save()
    except IntegrityError:
        return JsonResponse({"ok": False}, status=409)
    return JsonResponse({"ok": True, "activo": True, "vinculo": reg.sesion_huella})


@login_required
@never_cache
def abrir(request, pk):
    aviso = get_object_or_404(Notificacion, pk=pk, usuario=request.user)
    if request.session.session_key:
        huella = hashlib.sha256(request.session.session_key.encode()).hexdigest()
        operacion = OperacionFCM.objects.filter(
            aviso=aviso, dispositivo__usuario=request.user,
            dispositivo__sesion_huella=huella, resultado='aceptado', abierto_en__isnull=True,
        ).order_by('-pk').first()
        if operacion:
            OperacionFCM.objects.filter(pk=operacion.pk, abierto_en__isnull=True).update(abierto_en=timezone.now())
    url = aviso.url or reverse('notificaciones:centro')
    if not url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        url = reverse('notificaciones:centro')
    aviso.marcar_leida()
    return redirect(url)




@login_required
@never_cache
def monitoreo(request):
    from django.http import Http404
    from django.shortcuts import render
    if getattr(request.user, 'rol', None) != 'admin':
        raise Http404
    base = DispositivoFCM.objects.all()
    novedades = Notificacion.objects.filter(usuario_id=OuterRef('usuario_id'), pk__gt=OuterRef('ultimo_aviso'), leida=False, archivada_en__isnull=True, creada_en__gte=timezone.now()-timedelta(hours=24))
    ops = OperacionFCM.objects.all()
    return render(request, 'notificaciones/fcm_monitoreo.html', {
        'registrados': base.count(), 'activos': base.filter(activo=True).count(),
        'inactivos': base.filter(activo=False).count(),
        'usuarios': base.filter(activo=True).values('usuario_id').distinct().count(),
        'pendientes': base.filter(Exists(novedades), activo=True).count(),
        'reintentos': base.filter(activo=True, fallos__gt=0).count(),
        'aceptados': ops.filter(resultado='aceptado').count(),
        'abiertos': ops.filter(resultado='aceptado', abierto_en__isnull=False).count(),
        'errores': ops.filter(resultado='error').count(),
        'invalidos': ops.filter(resultado='invalido').count(),
        'ultimos_errores': ops.exclude(resultado='aceptado').order_by('-creada_en')[:20],
        'ultima_ejecucion': EjecucionFCM.objects.order_by('-iniciada_en').first(),
        'habilitado': os.getenv('FCM_ENABLED', '').lower() in ('1', 'true', 'yes'),
        'proyecto_configurado': bool(os.getenv('FIREBASE_PROJECT_ID', '').strip()),
    })

def sesion_vigente(reg):
    """Comprueba la sesion vinculada sin guardar su clave en el dispositivo."""
    from django.contrib.sessions.models import Session
    from django.utils.crypto import constant_time_compare
    if not reg.sesion_huella:
        return False
    for sesion in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if hashlib.sha256(sesion.session_key.encode()).hexdigest() == reg.sesion_huella:
            datos = sesion.get_decoded()
            return (str(datos.get('_auth_user_id', '')) == str(reg.usuario_id) and
                    constant_time_compare(str(datos.get('_auth_user_hash', '')), reg.usuario.get_session_auth_hash()))
    return False

def configuracion():
    if os.getenv('FCM_ENABLED', '').lower() not in ('1', 'true', 'yes'):
        return None
    proyecto = os.getenv('FIREBASE_PROJECT_ID', '').strip()
    if not proyecto:
        return None
    import firebase_admin
    try:
        return firebase_admin.get_app('dogger-fcm')
    except ValueError:
        return firebase_admin.initialize_app(options={'projectId': proyecto}, name='dogger-fcm')


def procesar(limite=100):
    from firebase_admin import messaging
    app = configuracion()
    if not app:
        raise RuntimeError('FCM desactivado o proyecto no configurado')
    ahora = timezone.now()
    ejecucion = EjecucionFCM.objects.create(iniciada_en=ahora)
    novedades = Notificacion.objects.filter(usuario_id=OuterRef('usuario_id'), pk__gt=OuterRef('ultimo_aviso'), leida=False, archivada_en__isnull=True, creada_en__gte=ahora-timedelta(hours=24))
    dispositivos = DispositivoFCM.objects.filter(Exists(novedades), activo=True, usuario__activo=True, usuario__is_active=True, disponible__lte=ahora).select_related('usuario').order_by('disponible', 'pk')[:limite]
    from django.contrib.sessions.models import Session
    from django.utils.crypto import constant_time_compare
    dispositivos = list(dispositivos)
    huellas = {reg.sesion_huella for reg in dispositivos if reg.sesion_huella}
    sesiones = {}
    if huellas:
        for sesion in Session.objects.filter(expire_date__gt=ahora).iterator():
            huella = hashlib.sha256(sesion.session_key.encode()).hexdigest()
            if huella in huellas:
                sesiones[huella] = sesion.get_decoded()
    enviados = errores = 0
    for reg in dispositivos:
        datos_sesion = sesiones.get(reg.sesion_huella) or {}
        if (str(datos_sesion.get('_auth_user_id', '')) != str(reg.usuario_id) or
                not constant_time_compare(str(datos_sesion.get('_auth_user_hash', '')), reg.usuario.get_session_auth_hash())):
            DispositivoFCM.objects.filter(pk=reg.pk, sesion_huella=reg.sesion_huella).update(activo=False)
            continue
        avisos = Notificacion.objects.filter(usuario_id=reg.usuario_id, pk__gt=reg.ultimo_aviso, leida=False, archivada_en__isnull=True, creada_en__gte=ahora-timedelta(hours=24))
        # Avanzar por orden evita saltarse avisos cuando llegan varios entre ciclos.
        aviso = _ocultar_recordatorios_anticipados(avisos).order_by('pk').first()
        ultimo = aviso.pk if aviso else None
        if not ultimo:
            continue
        reserva = timezone.now() + timedelta(minutes=2)
        if not DispositivoFCM.objects.filter(pk=reg.pk, activo=True, disponible=reg.disponible, ultimo_aviso=reg.ultimo_aviso).update(disponible=reserva):
            continue
        fila = DispositivoFCM.objects.filter(pk=reg.pk, activo=True, disponible=reserva)
        inicio = time.monotonic()
        try:
            texto = (aviso.titulo + ' ' + aviso.mensaje).casefold()
            canal = ('urgente' if 'urgente' in texto else 'ans' if 'ans' in texto else
                     'asignacion' if 'asignad' in texto else 'tickets' if aviso.tipo.startswith('ticket_') else 'sistema')
            messaging.send(messaging.Message(token=reg.token, data={'evento':str(ultimo), 'dogger_aviso':str(ultimo), 'canal':canal, 'vinculo':reg.sesion_huella}, android=messaging.AndroidConfig(priority='high', ttl=timedelta(hours=24))), app=app)
        except messaging.UnregisteredError as exc:
            fila.update(activo=False, fallos=reg.fallos+1)
            OperacionFCM.objects.create(dispositivo=reg, aviso=aviso, resultado='invalido', error_tipo=type(exc).__name__, duracion_ms=max(0, int((time.monotonic()-inicio)*1000)))
            errores += 1
        except Exception as exc:
            fila.update(fallos=min(100, reg.fallos+1), disponible=ahora+timedelta(minutes=min(60, 2**min(reg.fallos, 6))))
            OperacionFCM.objects.create(dispositivo=reg, aviso=aviso, resultado='error', error_tipo=type(exc).__name__[:80], duracion_ms=max(0, int((time.monotonic()-inicio)*1000)))
            errores += 1
        else:
            fila.update(ultimo_aviso=ultimo, ultimo_envio=timezone.now(), fallos=0, disponible=ahora)
            OperacionFCM.objects.create(dispositivo=reg, aviso=aviso, resultado='aceptado', duracion_ms=max(0, int((time.monotonic()-inicio)*1000)))
            enviados += 1
    ejecucion.terminada_en = timezone.now()
    ejecucion.aceptados = enviados; ejecucion.errores = errores
    ejecucion.save(update_fields=['terminada_en', 'aceptados', 'errores'])
    return enviados, errores
