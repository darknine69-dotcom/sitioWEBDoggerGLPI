# FCM: pruebas y lista de despliegue

Estado: **borrador para ensayo; no activar en produccion**. Firebase simulado y compilacion no prueban la entrega real. Los paquetes incrementales incluyen migraciones y requieren comparar sus hashes base con el servidor y probar sobre copia de seguridad.

## Resultados registrados el 22 de diciembre de 2026

- Django `check`: sin problemas. `makemigrations --check --dry-run`: sin cambios pendientes.
- FCM, Web Push y correo predespliegue: 21 pruebas correctas con SQLite y Firebase simulado.
- Android: compilacion debug correcta, package `com.dogger.centroayuda`, version 1.0.4 / versionCode 5. La firma debug es distinta a la APK de produccion y no permite actualizarla.
- ADB: ningun emulador ni telefono conectado. No se pudo probar recepcion real, sonidos, permisos, token, cambio de usuario ni Logcat.
- La regresion general fue iniciada; consultar el resultado final de su ejecucion antes de aprobar el despliegue.

## Lista previa a cualquier despliegue

- [ ] Completar la pantalla de configuracion Android y el envio de prueba iniciado por el usuario, con limite de frecuencia.
- [ ] Implementar y comprobar confirmaciones de recepcion; validar en dispositivo la apertura del enlace autenticado que registra el monitoreo.
- [ ] Validar el procesamiento de un aviso por dispositivo y ejecucion y su ventana de 24 horas; no existe una cola independiente por mensaje.
- [ ] Validar en MySQL/MariaDB de ensayo la migracion, la concurrencia, la renovacion de token, el cierre y cambio de usuario y las condiciones de carrera.
- [ ] Probar una cuenta de servicio y un telefono reales aislados; primer plano, segundo plano, pantalla bloqueada, red intermitente, canales, acceso a tickets y permisos.
- [ ] Comprobar la firma original y que el versionCode supere al de la version instalada antes de firmar produccion.
- [ ] Verificar el resultado final de la regresion general, respaldar datos, resolver diferencias del gestor y ensayar restauracion.
- [ ] Mantener `FCM_ENABLED=false` hasta terminar todos los puntos; la activacion y el despliegue no forman parte de este trabajo.

## cPanel / Firebase

Seguir [FCM_ANDROID.md](./FCM_ANDROID.md) para credenciales privadas, variables, migraciones, Cron, Passenger, comandos de diagnostico y firma. El script `scripts/diagnostico_fcm_cpanel.py` es de lectura y no envia mensajes. Para el envio de ensayo explicito se necesita una sesion activa, aviso y dispositivo propios, FCM configurado y `probar_notificacion_fcm --usuario ID --dispositivo ID --aviso ID --enviar`. La aceptacion no prueba recepcion.
