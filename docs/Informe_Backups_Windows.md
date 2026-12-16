# Dogger HelpDesk · Informe de validación — 16 de diciembre de 2026

**Resultado:** el flujo externo pasó la validación local. No se desplegó en producción ni se instaló una tarea persistente en el equipo.

## Evidencia

Última ejecución: 30 pruebas en 53,395 segundos, cero fallos, cero omisiones y código de salida 0. Django check sin incidencias; makemigrations --check --dry-run sin cambios. Pruebas: test_agente_windows, test_ciclo_backups, test_backup_config, test_backups y test_diagnostico_cola_backups de apps.tickets. Se usó SMOKE_TEST_SQLITE=1 para la cola Django y DOGGER_TEST_MYSQL_BIN apuntando a las herramientas de MySQL Server 8.0 para activar la prueba real.

- HTTPS local con certificado de prueba y validación TLS. Transferencias db, source, media y full. El cuerpo full de ensayo fue de 403.058 bytes. Compresión y cifrado en destino temporal de Windows, verificación SHA-256 y etiqueta GCM, confirmación y registro en Django. Se compararon los bytes de código y multimedia recuperados.
- MySQL 8.0.16 independiente, directorio temporal, puerto local y esquemas de origen y restauración separados. Volcado con mysqldump e importación con mysql. Comparación de dos tickets sintéticos y un comentario, siguiente identificador 3 y rechazo de una clave foránea inexistente. Se corrigió el cierre del proceso temporal después de un error inicial de limpieza. La repetición y la regresión final pasaron.
- La comprobación heredada de restauración SQLite de 51 tablas es una prueba diferente. No se restauró una base de producción ni se ensayó el arranque de la aplicación completa con datos reales.
- Se probaron dos solicitudes durante una transferencia activa, descarte de confirmación obsoleta, pérdida de respuesta, reenvío de recibo, límite de tres intentos, retención, autenticación, rechazo de HTTP, rutas peligrosas, clave incorrecta, corrupción y truncamiento. Espacio insuficiente y fallo de cifrado se simularon. Se bloqueó el uso de ZipFile y TemporaryDirectory durante las transferencias y se comprobó la ausencia de ZIP y SQL en el proyecto de prueba.

## Entrega y límites

Se verificaron CRC de ambos ZIP y SHA-256 de los 12 archivos del manifiesto cPanel. Modelos y rutas del ZIP conservan cambios específicos de la referencia del hosting; se comprobó su sintaxis, pero la suite se ejecutó sobre el repositorio local. Antes de activar, verificar hashes base con el gestor y probar la migración 0068 en staging sobre 0067. No forzar diferencias. El instalador PowerShell pasó análisis de sintaxis; no se registró una tarea real. Ver manual de instalación y restauración.

Pendiente en el entorno del proveedor: validar permisos y versión del cliente de volcado, cabeceras de autorización, límites de Passenger y almacenamiento intermedio del proxy. Probar con un volumen representativo, revisar la tarea con la sesión cerrada si aplica y repetir recuperación en staging. No se midieron escrituras concurrentes de producción, MariaDB ni todos los sistemas Windows. MySQL garantiza una instantánea transaccional para InnoDB, no una instantánea atómica conjunta con el sistema de archivos.

## SHA-256 de distribución

- Dogger_cPanel_Windows_0068.zip: e962c636b5ac51cd6ec1547a9b3003c03cc2d6140a70a2db1851554385a339d5
- Dogger_Agente_Windows.zip: 96ed984376492660b5cddac8526b306ecb02ddb2c6eed25430b1cb979e0d5c01
