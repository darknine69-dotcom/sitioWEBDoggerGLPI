# Calificaciones e integridad: avance de validación

**Estado: parcial; no autoriza despliegue.** Puntos anteriores preservados: `9c7ad7a`, `e33f4dd`.

## Cambios

- `Ticket.save_base()` rechaza actualizaciones directas que omiten `save()`. La consulta del técnico anterior usa el alias de base indicado. La protección no es una barrera para SQL directo o Python arbitrario; carga de fixtures mediante `save_base(raw=True)` requiere validación adicional.
- `registrar()` y `registrar_ticket_una_vez()` bloquean la fila del usuario dentro de la transacción para serializar votos del mismo usuario, sin cambiar la alternancia o la idempotencia por ticket.
- `0065_unicidad_calificacion_general` detecta duplicados antes del DDL y crea unicidad general en MySQL y SQLite sin eliminar datos. SQL Server conserva la restricción compuesta existente. La reversión es intencionalmente `noop`: no elimina índices ni columna automáticamente; el procedimiento de recuperación y cada estado parcial deben validarse antes del despliegue.

## Pruebas

- SQLite aislado: 11 pruebas de calificaciones, edición y alta aprobadas; salida 0; 12,18 s totales (`regresion_calificaciones_0065.stderr.txt` y `.resultado.txt`).
- MySQL 8.0.16 local Windows/InnoDB: una prueba con dos conexiones simultáneas para voto general y por ticket, más intentos de inserción duplicada, aprobada; salida 0; 20,21 s totales (`mysql_votos_integridad_final.stderr.txt` y `.resultado.txt`).
- Durante la prueba se observó que MySQL normaliza la expresión generada como `ISNULL`; se adaptó la validación de 0065 y la nueva ejecución pasó. Los avisos W036 de Django siguen presentes.
- `manage.py check` y `makemigrations --check --dry-run` en SQLite finalizaron con salida 0 antes del ajuste final de validación de expresión, que no modifica el estado Django.

## Pendientes críticos

No se ejecutó MySQL 8.0.46 en Linux con `lower_case_table_names=0`: el motor Docker no estaba disponible. No se completaron la validación de definiciones, intercalaciones y estados parciales de 0063/0064; históricos completos; deadlocks y todas las reglas de autoasignación; ni los fixtures y suite general. No se probaron SQL Server, MariaDB o el hosting real. No se modificaron las migraciones históricas ni datos de producción y no se ejecutaron migraciones en cPanel.
