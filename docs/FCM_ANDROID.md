# FCM Android: instalacion y diagnostico

**Estado: integracion en desarrollo, no activar en produccion.** Los comandos y pruebas simuladas no demuestran entrega al dispositivo. En la ultima revision no habia dispositivos ADB conectados. Los cambios incluyen migraciones 0014 a 0017 de notificaciones.

## Firebase

1. En Firebase registrar la aplicacion Android con identificador `com.dogger.centroayuda` y descargar `google-services.json`. Este archivo es configuracion de cliente, no una cuenta de servicio. El ZIP del proyecto no lo incluye: copiarlo a `app/google-services.json` antes de compilar.
2. Para el servidor, configurar Application Default Credentials de una identidad de servicio autorizada para FCM HTTP v1. Si se utiliza una clave de cuenta de servicio, guardarla con permisos restrictivos fuera del proyecto y del directorio publico. Nunca incluirla en una APK, ZIP, Git ni logs. Preferir credenciales sin clave cuando el proveedor las admita.
3. Mantener `FCM_ENABLED=false` hasta verificar identidad, proyecto, migraciones y pruebas de aceptacion. Definir `FIREBASE_PROJECT_ID` y `GOOGLE_APPLICATION_CREDENTIALS` en el entorno privado de la aplicacion y del cron; la ultima apunta al archivo privado, no a google-services.json.

## cPanel / Passenger

1. Respaldar archivos y base de datos; ensayar la migracion sobre una copia de la base real. Verificar la version desplegada y conflictos del gestor antes de reemplazar archivos. El ZIP solo esta preparado para ensayo, no es autorizacion para producir.
2. Con el Python de la aplicacion instalar `pip install -r requirements.txt`. Aplicar `python manage.py migrate` despues del ensayo y respaldo. No modificar .env desde un ZIP.
3. Usar las mismas variables de entorno y el mismo virtualenv para Passenger y Cron. Una vez validado y autorizado, programar cada minuto `cd /RUTA/PROYECTO && /RUTA/VENV/bin/python scripts/procesar_fcm_cpanel.py`; sustituir ambas rutas por las del hosting. Si FCM esta desactivado el comando no envia. El mismo archivo sirve para «Ejecutar script Python» con el entorno de la aplicacion.
4. Reiniciar la aplicacion desde Setup Python App o mediante el mecanismo Passenger que el hosting proporciona. No crear cron duplicados.
5. En la opcion Ejecutar script Python se puede usar `scripts/diagnostico_fcm_cpanel.py` desde la instalacion; no imprime tokens ni envia mensajes. Verificar variables del proceso cPanel sin exponer sus valores. Comandos: `python manage.py comprobar_firebase`, `python manage.py estado_dispositivos_fcm`, `python manage.py procesar_notificaciones_fcm`.
6. `probar_notificacion_fcm --usuario ID --dispositivo ID --aviso ID` valida sin enviar; agregar `--enviar` solo en entorno de prueba. El dispositivo, la sesion y el aviso deben pertenecer al mismo usuario. Aceptado por Firebase no equivale a recibido o visualizado.

## Android y firma

Abrir `android_dogger_fcm` en Android Studio, configurar SDK y colocar el google-services.json del proyecto correcto. El paquete sigue siendo `com.dogger.centroayuda`; la version de prueba es 1.0.4 / versionCode 5. Compilar debug con Gradle. Una APK debug usa una firma de depuracion y no debe reemplazar la instalacion firmada de produccion. Para publicacion usar la clave original, mismo applicationId y un versionCode superior; nunca entregar la clave.

El registro usa el token FCM y la sesion web autenticada; WorkManager reintenta con conexion, y el receptor usa datos genericos para evitar contenido sensible en la pantalla bloqueada. Los canales `dogger_*_v1` respetan ajustes del usuario y tienen tonos originales incluidos. Android puede retrasar entregas por bateria/red y no se promete entrega tras detencion forzada.

## Pendiente antes de produccion

- Probar en un dispositivo fisico con permiso concedido y denegado, canales activos/desactivados, primer plano, segundo plano, pantalla bloqueada, perdida de red, token renovado, cierre/cambio de cuenta y enlaces autorizados.
- Completar pantalla de estado nativa, prueba iniciada por usuario autenticado con limites y confirmacion de recepcion. El monitoreo registra la apertura del enlace autenticado en la misma sesion, no demuestra que un mensaje fue recibido en todos los casos. El procesador avanza un aviso por dispositivo y ejecucion, con una ventana de 24 horas; no hay una cola persistente de mensajes independiente.
- Revisar cualquier mensaje en transito durante cambio de sesion; la asociacion de sesion reduce el riesgo pero no se ha validado en Android fisico.
- Validar concurrencia y migraciones en MySQL/MariaDB y SQL Server de ensayo; probar reintentos, tokens invalidos, Web Push, Graph y colas sin afectar tickets.
- Confirmar firma y entrega real. Mantener el servicio desactivado hasta cumplir la lista.
