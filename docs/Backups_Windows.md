# Dogger HelpDesk · copias externas

## Alcance y requisitos

Actualización incremental sobre la versión de cPanel del 15–16 de diciembre con la migración 0067, la configuración de backups y el ciclo instalados. El destino inicial de los trabajos y programas existentes es Hosting. Una programación por tipo, con un destino; se pueden pedir copias manuales al otro destino. Un agente por instalación y carpeta exclusiva. Esta guía no autoriza restaurar sobre producción.

## Preparación en Windows

1. Usar Windows 10/11 o Server con Python 3.12 o posterior, PowerShell, NTFS, conectividad HTTPS y una cuenta dedicada sin privilegios administrativos. Descomprimir el paquete en una carpeta privada. Ejecutar en PowerShell, sustituyendo el dominio:

~~~powershell
.\Instalar.ps1 -Url 'https://dominio.example/panel/backups/agente/v1/' -Destino 'D:\Dogger\Backups' -Retencion 7 -Minutos 5
~~~

2. El instalador crea un entorno en %LOCALAPPDATA%\DoggerAgent e instala cryptography. La configuración privada config.json contiene el token aleatorio y una clave AES independiente. Custodiar una copia cifrada de esta configuración en un gestor de secretos externo y probar su recuperación. Nunca subirla al hosting, adjuntarla a incidencias o guardarla junto al respaldo. Para cambiar el destino, pausar la tarea, preparar otra carpeta privada, mover también los recibos y ajustar destino en config.json. No reutilizar la carpeta para otra instalación. Reinstalar no regenera claves. Rotar el token con 32 bytes aleatorios hexadecimales, cambiando también su hash en el servidor. Conservar las claves anteriores para copias antiguas.
3. Copiar únicamente la línea DOGGER_AGENT_SHA256 que imprime el instalador a Setup Python App. La tarea Dogger-Backups-Windows se ejecuta con sesión iniciada. Para operación desatendida, configurar en el Programador «Ejecutar tanto si el usuario inició sesión como si no» con la misma cuenta dedicada y su perfil; introducir la contraseña solo en el diálogo de Windows. No activar privilegios elevados. Revisar el historial de la tarea y agente.log. El equipo debe estar encendido.
4. Para una prueba manual, pausar la tarea y ejecutar:

~~~powershell
$dir = Join-Path $env:LOCALAPPDATA 'DoggerAgent'
& "$dir\venv\Scripts\python.exe" "$dir\agente.py" "$dir\config.json"
~~~

## cPanel / Passenger

1. Probar antes en staging. Respaldar la versión desplegada. Revisar el plan del gestor universal; detenerse si los hashes base difieren y fusionar las diferencias. La referencia es una reconstrucción, no una lectura del servidor. No instalar archivos de Windows en el hosting. En el entorno virtual comprobar que 0067 está aplicada y que no hay otra rama posterior. Revisar y aplicar únicamente la actualización aprobada:

~~~sh
python manage.py showmigrations tickets
python manage.py migrate tickets 0068 --plan
python manage.py migrate tickets 0068
python manage.py check
~~~

2. Definir DOGGER_AGENT_SHA256 en Passenger. Para db y full, configurar DOGGER_AGENT_MY_CNF como ruta absoluta a un archivo de opciones fuera del proyecto, public_html, media y static. Propietario: usuario de la aplicación; permisos 0600. No crear este archivo en el repositorio. Formato:

~~~ini
[client]
user=usuario_de_respaldo
password="valor_del_gestor_de_secretos"
~~~

Usar una cuenta exclusiva de lectura limitada al esquema y con acceso a todos sus objetos: SELECT, SHOW VIEW, TRIGGER, EVENT y lectura de definiciones de rutinas según el motor. No otorgar permisos de administración o escritura generales. Para MySQL remoto exigir TLS con verificación de identidad en el cliente y Django. El servidor y el nombre de base se toman de Django. Debe existir mariadb-dump o mysqldump compatible en PATH; si hay ambos se prefiere mariadb-dump. Si el proveedor restringe procesos, privilegios o tiempos, pedir habilitación o usar el sistema de hosting por separado. No hay sustitución automática por dumpdata.

3. Reiniciar Passenger. Exigir HTTPS desde el primer salto, sin redirecciones. Permitir POST en /panel/backups/agente/v1/ con Authorization preservado, sin caché, registro de cabeceras sensibles, compresión de respuesta ni buffering a disco. Limitar IP en el proxy si es fija, tamaño de petición a 2 KiB y frecuencia por IP. No confiar en X-Forwarded-Proto del cliente. Configurar la señal de HTTPS únicamente en un proxy controlado. Mantener DEBUG desactivado. Asegurar tiempos de espera del proxy suficientes. En hosting compartido confirmar estos ajustes con el proveedor.
4. Mantener el Cron existente de ciclo_backups para encolar programaciones; el agente solo recoge trabajos ya creados. No duplicar el Cron. En Copias de seguridad seleccionar Agente Windows en Crear o Configurar, guardar con contraseña y probar primero media. Hosting mantiene su clave, directorio, verificador, limpieza y descargas. Para copias externas la descarga no está disponible en la web.
5. Verificar que el historial cambia de Pendiente a En ejecución, Verificando y Completado, que el SHA-256 coincide con Get-FileHash y que hay un archivo .dg y un recibo .ok. Solo una confirmación del agente autenticado con la huella de la transferencia permite completar. El servidor confía en el agente para la comprobación física del disco. Si se sospecha compromiso, deshabilitar el hash y revocar el token.

## Operación y límites

Flujo DOG1 por bloques de 128 KiB, comprimido gzip y cifrado localmente con AES-256-GCM (DGW1, identificador de trabajo, nonce aleatorio de 96 bits y etiqueta de 128 bits). Windows comprueba la etiqueta y SHA-256 del contenido, sincroniza, renombra y relee el archivo definitivo. No es un ZIP. No borrar .pending ni .ok: identifican confirmaciones pendientes y copias gestionadas. Los recibos no contienen la clave AES. Una transferencia interrumpida reinicia una nueva instantánea, no concatena SQL. Tres intentos por trabajo; una reserva abandonada vence a los 40 minutos al consultar de nuevo. Tras fallar tres veces, corregir la causa y solicitar otra copia. Una confirmación perdida se reenvía sin volver a descargar. Retención por tipo al confirmar: prevalece la programación Windows activa; en otro caso se utiliza retencion del agente. Se eliminan solo archivos coincidentes con sus recibos. Para preservar una copia histórica trasladar una copia verificada fuera de la carpeta gestionada.

Máximo 2 GiB de flujo sin comprimir, 50.000 archivos, 30 minutos de generación, 90 segundos sin respuesta y reserva de disco de 64 MiB. Preparar espacio para todos los archivos conservados y una copia más. Sin ZIP ni SQL temporal en el código de exportación. El servidor web o el motor pueden usar temporales internos fuera del control de Django. Se exige InnoDB, --single-transaction y --quick. Evitar operaciones DDL y cambios de archivos durante el proceso: se compara el inventario antes/después, pero no existe una transacción única entre archivos y MySQL. Para un corte coordinado suspender escrituras, despliegues y otros productores. Se conserva la selección del motor para código y multimedia, sin archivos ocultos, enlaces ni credenciales externas. No incluir secretos incrustados en el código. No se copian cuentas del servidor MySQL, configuración externa ni permisos del sistema operativo.

## Restauración aislada

En un equipo desconectado de producción, recuperar la configuración privada y el archivo. Usar un directorio nuevo, no publicado, con espacio suficiente y ACL privada. Comparar SHA-256 con el historial. Ejemplo:

~~~powershell
$dir = Join-Path $env:LOCALAPPDATA 'DoggerAgent'
Get-FileHash 'D:\Dogger\Backups\dogger_full_123.dg'
& "$dir\venv\Scripts\python.exe" "$dir\agente.py" "$dir\config.json" --restore 'D:\Dogger\Backups\dogger_full_123.dg' --out 'D:\Dogger\Ensayo123'
~~~

Mantener el nombre original. Se autentica antes de extraer y se publica el directorio únicamente al terminar. Importar database/database.sql en un servidor desechable sin conexiones externas, con eventos desactivados y un esquema vacío. Desde el cliente mysql conectado explícitamente a esa instancia, con cuenta limitada al ensayo:

~~~sql
USE dogger_ensayo;
SOURCE D:/Dogger/Ensayo123/database/database.sql;
~~~

Revisar definidores de vistas, rutinas y eventos. Comparar conteos y relaciones; probar secuencias y un ticket sintético. Restaurar media y source solo en el entorno de ensayo, con secretos de pruebas independientes, correo, Graph y tareas externas desactivados. Documentar el resultado por separado: «Completado» no equivale a restauración probada. Si se pierde la clave AES no hay recuperación desde cPanel.

Para desactivar: detener la tarea, deshabilitar las programaciones Windows y quitar el hash de Passenger. No revertir la migración con trabajos externos aún registrados. Las copias de Hosting continúan por su flujo original.
