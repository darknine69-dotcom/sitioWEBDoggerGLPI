# Avisos en segundo plano

## cPanel / Passenger

1. En el entorno virtual de la aplicación (Python 3.10 o posterior), desde la raíz:

       python -m pip install -r requirements.txt
       python manage.py migrate notificaciones
       python manage.py collectstatic --noinput

2. Si no existe ya una clave VAPID, crearla **una vez**, fuera del proyecto y del directorio web:

       umask 077
       mkdir -p "$HOME/.dogger"
       (set -C; openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:prime256v1 > "$HOME/.dogger/push.pem")

   No sobrescribirla. Guardar una copia privada; rotarla requiere volver a suscribir los dispositivos. No reutilizar claves de backups.

3. Definir en Setup Python App y en el entorno del Cron (o en el archivo privado de entorno que carga Django):

       DOGGER_VAPID_KEY_FILE=/home/halimenh2/.dogger/push.pem
       DOGGER_VAPID_CONTACT=mailto:soporte@dogger.com.co

   Confirmar el contacto y reiniciar Passenger. La clave privada no va en el navegador, Git ni el APK. Permitir HTTPS saliente a los servicios push. Proteger los datos de suscripción como credenciales.

4. Ejecutar cada minuto en Cron, sustituyendo las rutas por la raíz y el intérprete de Setup Python App:

       * * * * * cd /RUTA/PROYECTO && /RUTA/VIRTUALENV/bin/python manage.py enviar_push

   En el formulario de cPanel seleccionar cada minuto y pegar solo desde cd. No reemplazar los otros Cron. Procesa hasta 100 dispositivos por ejecución y agrupa avisos nuevos no leídos de las últimas 24 horas. Reintenta errores transitorios y descarta suscripciones 404/410. La aceptación por el proveedor no demuestra recepción en pantalla.

## Navegador y Android

Desde HTTPS, abrir Configuración → Notificaciones → Activar y conceder permiso en cada navegador. Si se bloqueó, cambiar permisos del sitio y del sistema operativo. En equipos compartidos desactivar antes de salir: la suscripción sobrevive al cierre de sesión. El aviso no contiene información de tickets. Al tocarlo se abre el centro de notificaciones, sujeto a la sesión.

Para Android Studio con Trusted Web Activity, usar el [flujo de Bubblewrap](https://developer.chrome.com/docs/android/trusted-web-activity/quick-start) con el sitio desplegado:

    bubblewrap init --manifest=https://soporte.dogger.com.co/notificaciones/dogger.webmanifest

Abrir el proyecto generado con Android Studio, usar el identificador y firma de la aplicación real, configurar la delegación de notificaciones y publicar en /.well-known/assetlinks.json la asociación con la huella SHA-256 del certificado de distribución. Si se usa Play App Signing, usar su certificado de firma, no el de carga. Verificar permisos de notificaciones en Android y Chrome. No sustituir la APK existente sin probar la firma y la asociación.

Un WebView normal no equivale a una TWA. Para conservar ese contenedor se necesita implementar Firebase Cloud Messaging nativo y vincular de forma autenticada los tokens al servidor; no enviar esos tokens a la API Web Push.

## Prueba de aceptación

Con una cuenta de prueba, activar el dispositivo y cerrar la pestaña sin forzar la detención de Chrome. Desde otra cuenta provocar un aviso nuevo para la primera. Esperar un ciclo de Cron, comprobar recepción, pulsar y verificar que abre /notificaciones/. Repetir tras desactivar: la campana debe seguir funcionando sin push. Si falla, comprobar permisos, salida HTTPS, variables de ambos procesos y la salida del comando. No registrar claves ni endpoints de suscripción.
