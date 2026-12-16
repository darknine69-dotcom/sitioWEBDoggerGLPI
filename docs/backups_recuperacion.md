# Backups de Dogger HelpDesk

## Alcance y estado

El módulo crea trabajos persistentes para base de datos, multimedia, código o copia completa. El trabajador los genera en una carpeta temporal privada, comprueba el manifiesto, SHA-256 y, para la base de datos, la autenticación AES-256-GCM; solo entonces publica el ZIP por renombrado atómico. La clave de cifrado no se incluye en la copia. El contenido multimedia y el código no están cifrados: trate **todo el ZIP** como información confidencial, incluso al descargarlo. Los nombres típicos de credenciales, archivos `.env`, claves privadas, cachés y otros ZIP se excluyen; no es posible detectar automáticamente secretos escritos dentro de código o documentos.

No se ha certificado para producción, mi.com.co, MySQL/MariaDB ni SQL Server. Antes de depender de este módulo realice una restauración aislada con el mismo motor, verifique datos y permisos y mantenga otra copia fuera del servidor.

## Configuración en cPanel y Passenger

1. Cree fuera de `public_html`, del proyecto, de `MEDIA_ROOT` y de `STATIC_ROOT` una carpeta privada **existente**, por ejemplo `/home/<USUARIO_CPANEL>/dogger_backups`, propiedad del usuario de la aplicación y con permisos `700`. Sustituya los marcadores por las rutas reales. Compruebe que no pueda consultarse por HTTP.
2. Configure `DOGGER_BACKUP_DIR` con la ruta absoluta real de esa carpeta en el entorno de Passenger y también en el entorno de cada tarea Cron. No se crea ni habilita automáticamente.
3. Configure `DOGGER_BACKUP_KEY` con 32 bytes aleatorios codificados con base64 URL-safe; guárdela en un gestor de secretos externo, separado de los ZIP. Por ejemplo, genere la clave en un entorno seguro con `python -c "import secrets,base64; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`. No incluya la clave en scripts, ZIP, historial público ni mensajes. Perderla impide recuperar las bases cifradas; cambiarla requiere conservar la anterior para verificar y recuperar copias antiguas.
4. Con el entorno virtual real de la aplicación, instale las dependencias de `requirements.txt` y ejecute `python manage.py migrate` y `python manage.py check`. Se incluye la migración 0067; las programaciones iniciales (diaria de base 02:00 y semanal completa domingo 03:00) se crean **desactivadas**. Reinicie Passenger desde cPanel después de desplegar. No ejecute migraciones durante una restauración de prueba en la base activa.
5. Configure Cron en la zona horaria de la aplicación (`America/Bogota`) usando el intérprete y la ruta reales del servidor. Por ejemplo, ejecute cada cinco minutos `cd <RUTA_APP> && <RUTA_VENV>/bin/python manage.py ejecutar_backups_programados` y, en otra tarea, `cd <RUTA_APP> && <RUTA_VENV>/bin/python manage.py procesar_backups`. Configure una tarea diaria para `vigilar_backups` y, tras revisar su simulación, otra para `limpiar_backups --aplicar --temporales`. Sustituya marcadores; no se puede deducir la ruta de su hosting desde el equipo local. Cron debe recibir las mismas variables de entorno y no debe escribirlas en logs.

Para una primera copia en cola ejecute `python manage.py crear_backup --tipo completo` y después `python manage.py procesar_backups`. Identifique el nombre en la vista administrativa y ejecute `python manage.py verificar_backup NOMBRE.zip`. El acceso a la vista y a la descarga requiere administrador; las acciones sensibles piden la contraseña nuevamente.

### Si cPanel solo permite ejecutar un script Python

Use `scripts/backups_cpanel.py` con el intérprete del entorno virtual y las variables de entorno de la aplicación. `DOGGER_BACKUP_ACTION` acepta `migrar`, `check`, `crear`, `programar`, `procesar`, `vigilar`, `verificar` o `limpiar_simulacion`. Para `crear` indique `DOGGER_BACKUP_TYPE` (`db`, `media`, `source`, `full`); para `verificar`, `DOGGER_BACKUP_ARCHIVO`. El script **no** aplica retención ni restaura datos por sí mismo. Si la interfaz no permite establecer variables de entorno o programar la ejecución, solicite al hosting el mecanismo compatible; no guarde credenciales dentro del script.

## Motores de base de datos

El modo predeterminado es nativo; para elegir explícitamente el volcado lógico use DOGGER_BACKUP_DB_MODE=logico. En SQL Server DOGGER_SQLSERVER_BACKUP_DIR debe coincidir con DOGGER_BACKUP_DIR y ser accesible por SQL Server y la aplicación. Se ejecutan BACKUP DATABASE y RESTORE VERIFYONLY con CHECKSUM; se requieren permisos. El archivo temporal nativo no está cifrado durante su creación; revise posibles residuos tras interrupciones. Este método no se ha validado aún en SQL Server.

El manifiesto nuevo de copia de base de datos se firma con HMAC derivado de la clave externa. Los archivos antiguos no tienen autenticación de manifiesto y deben tratarse como no autenticados. DOGGER_BACKUP_KEY_ID identifica la versión sin incluir la clave. Guarde una copia de la clave en un gestor de secretos independiente; si se pierde no es posible descifrar los datos. Conserve las claves antiguas para sus copias.

- SQLite usa la API nativa `backup` sobre una conexión activa y después cifra la instantánea.
- MySQL/MariaDB utiliza `mariadb-dump` o `mysqldump` con `--single-transaction` si está instalado. El archivo temporal de cliente está en el directorio privado y la contraseña no se pasa por argumentos. Las tablas no transaccionales, privilegios insuficientes y cambios de esquema concurrentes pueden impedir una instantánea consistente. El comando solicita rutinas, eventos y disparadores; compruebe los permisos en su hosting.
- El modo lógico explícito usa dumpdata y no equivale a un backup nativo ni garantiza consistencia entre tablas.

## Verificación y restauración aislada

`verificar_backup NOMBRE.zip` valida rutas, inventario, tamaño, SHA-256 y autenticación AES-GCM con la clave externa. No extraiga ZIP no verificados ni los ubique en una ruta pública. La comprobación detecta corrupción, no prueba por sí sola la recuperabilidad de todos los datos.

Para una copia SQLite de tipo `db` o `full`, con la clave original configurada, utilice `python manage.py probar_restauracion_backup NOMBRE.zip --destino <RUTA_ABSOLUTA_NUEVA_Y_AISLADA> --confirmar RESTAURAR-AISLADO`. El comando rechaza destinos existentes, públicos o relacionados con el proyecto, el almacenamiento o MEDIA_ROOT; extrae únicamente la base y multimedia, valida el cifrado y ejecuta `PRAGMA integrity_check`. Compruebe después usuarios, tickets, relaciones, adjuntos, consecutivos y reservas en ese entorno. No sustituye una recuperación completa de aplicación ni restaura MySQL/SQL Server.

Para MySQL/MariaDB y SQL Server utilice una instancia temporal separada, cuentas y nombres de base distintos, sin conectividad de escritura a producción. La importación, creación de esquema, objetos del motor y validación deben realizarse con las herramientas del proveedor y personal autorizado. Una copia `dumpdata` requiere preparar una base aislada con esquema compatible y usar `loaddata` solo tras revisar sus limitaciones; no sobrescriba producción. Antes de cualquier recuperación real, obtenga otra copia independiente, verifique compatibilidad de aplicación y migraciones, confirme el destino y acuerde una ventana de mantenimiento.

## Retención, alertas y restricciones

`limpiar_backups` sin argumentos solo enumera candidatos; `--aplicar` los elimina. Solo considera archivos registrados, completados y verificados, conserva al menos la última copia válida de cada tipo y omite copias protegidas. La política actual es **un número por tipo**, no una clasificación independiente de copias diarias, semanales y mensuales. `--temporales --aplicar` elimina únicamente directorios temporales propios con contenido reconocido y más de dos horas, bajo bloqueo. Una interrupción forzada puede dejar `.dogger_backup_lock`; confirme por medios del sistema que no existe un trabajador activo antes de retirar ese bloqueo manualmente. Revise también trabajos que hayan quedado en ejecución.

Las alertas de éxito, fallo, espacio o retraso se registran en las notificaciones internas según configuración. No se envían correos por Graph ni archivos adjuntos, y una tarea Cron detenida no puede alertar de su propia detención: utilice supervisión externa. La cuenta configurada puede descargar copias antiguas sin manifiesto, pero solo las copias del sistema con manifiesto pueden verificarse y participar en retención.

Mantenga al menos una copia externa cifrada en almacenamiento de otro proveedor, con acceso restringido y la clave separada. La transferencia externa automática todavía no está implementada. Registre periódicamente una restauración de prueba completa antes de considerar vigente cualquier política de recuperación.
