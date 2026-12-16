# Validación MySQL aislada: avance previo al despliegue

Estado: **parcial; no aprobado para despliegue**. Punto de recuperación anterior: commit `9c7ad7a`.

## Continuación: integridad y autoasignación

- Se reprodujo en MySQL 8.0.16 la inserción de dos elementos ficticios con el mismo observador y correo: la restricción condicional de Django no se aplicaba.
- Se añadió `0064_unicidad_milista_mysql`: comprueba duplicados por usuario, punto y correo antes de cualquier DDL, sin modificarlos; crea índices únicos MySQL y una columna generada para excluir correos vacíos. En SQLite y SQL Server no modifica el esquema. En una base ficticia con duplicados detuvo la migración con un error explícito; tras retirar únicamente el duplicado creado para la prueba, se aplicó correctamente.
- `test_mysql_milista_aislado`: 2 pruebas aprobadas, salida 0, 19,19 s totales. Comprueba los tres índices, correos vacíos y la repetición de 0063 tras simular ausencia del índice nuevo. La primera simulación falló porque MySQL necesitaba el índice para una clave foránea; la prueba se corrigió para mantener un índice auxiliar en la base desechable. Evidencia: `mysql_integridad_final.stderr.txt` y `mysql_integridad_final.resultado.txt`.
- `test_mysql_asignacion_aislada`: 2 pruebas aprobadas, salida 0, 19,24 s totales. Se verificaron ausencia de candidatos, preferencia de categoría, cobertura por punto, técnico deshabilitado, conservación de asignación y dos decisiones simultáneas con capacidad para una sola, sin simular `select_for_update`. Evidencia: `mysql_asignacion_reglas_final.stderr.txt` y `mysql_asignacion_reglas_final.resultado.txt`.
- La ejecución inicial de asignación encontró contaminación entre pruebas por el `flush` de nombres mixtos en MySQL/Windows; la limpieza ORM está restringida al host, puerto y nombre exactos de la base de prueba. No se cambió el motor productivo.
- Pendientes: validar 0064 en MariaDB y sus estados parcialmente aplicados, todas las variantes de carga y rotación, deadlocks y reinicio, históricos con todas sus relaciones, adaptación de fixtures y regresión completa. No se ha confirmado la versión del hosting ni se autoriza despliegue.

## Entorno

Instancia MySQL Community 8.0.16 independiente, InnoDB, enlazada a `127.0.0.1:13316`, con directorio de datos temporal nuevo. Django 5.2.17 y PyMySQL 1.2.3. Datos ficticios; no se usaron los servicios MySQL/MariaDB locales existentes ni credenciales de producción. Se elevó el máximo de conexiones de esa instancia temporal a 300 para la prueba; esto no representa el límite del hosting. No se ha confirmado la versión de mi.com.co.

## Resultados

- Instalación nueva: migraciones hasta tickets 0062 completadas. MySQL emitió cuatro advertencias `models.W036`: tres restricciones únicas condicionales de `ElementoMiLista` no se crean y Django también advierte sobre la restricción condicional de Ticket. Se verificó por introspección que el índice único físico `ticket_consecutivo_global_unico` existe; las restricciones de `ElementoMiLista` requieren revisión independiente.
- Base histórica ficticia: desde 0054 se creó `DG-BO-0123`; tras migrar hasta 0062 se verificaron código, estado abierto, duración ANS 12 y consecutivo 123; el contador quedó en 123 y el nuevo ticket obtuvo `DG-ME-0124`. No se verificaron todas las relaciones, fechas ni todos los campos ANS históricos.
- Prueba real con conexiones independientes y barrera de arranque para 10, 50 y 100 hilos: 160 tickets, consecutivos y códigos únicos. El bloque final incluyó además rollback, eliminación definitiva y una autoasignación básica sin simular `select_for_update`: 3 pruebas aprobadas, 0 fallos, salida 0, 33,31 s totales y 14,923 s de pruebas. Evidencia: `mysql_aislado_reparado.stderr.txt` y `mysql_aislado_reparado.resultado.txt`. La ejecución posterior con corrección de índices también pasó: `mysql_aislado_validacion.stderr.txt` y `mysql_aislado_validacion.resultado.txt`, 31,34 s totales.
- Autoasignación individual con técnico habilitado, categoría, prioridad alta y cobertura general: aprobada usando MySQL real y `select_for_update`, sin mocks; 17,21 s totales, evidencia `mysql_autoasignacion.stderr.txt` y `mysql_autoasignacion.resultado.txt`. No se cubrieron todas las reglas de capacidad, cobertura, carga ni rotación.

## Defecto y corrección

En MySQL/Windows la introspección devolvió nombres de tablas en minúsculas y la migración histórica 0017 omitió la columna `ticket_id` y el índice de `CalificacionesTecnicos`; la eliminación ORM produjo `OperationalError 1054`. No se modificó esa migración histórica. Se añadió `tickets.0063_reparar_columna_calificacion`, con comprobaciones repetibles, creación del índice nuevo antes de retirar el antiguo y sin alteración en otros motores. Aplicada solo en las bases aisladas: la columna y el índice nuevo se verificaron mediante `SHOW COLUMNS` y `SHOW INDEX`. Su recuperación ante interrupción en cada paso y datos históricos reales no se ha validado.

En MySQL/Windows, el `flush` de Django omite `Tickets` por la diferencia de mayúsculas; la prueba aislada elimina explícitamente sus tickets en `setUp` después de comprobar host, puerto y nombre exacto de la base de prueba. No se deshabilitan las protecciones de creación.

## Pendiente

No se realizaron pruebas exhaustivas de deadlocks, reinicio, restauración, integridad de todas las relaciones históricas, permisos, notificaciones o papelera; tampoco se adaptó toda la suite. Deben verificarse las restricciones condicionales de `ElementoMiLista`, el procedimiento de recuperación de 0063 y la compatibilidad con la versión real del hosting. MariaDB y SQL Server reales no se probaron. No se ha modificado producción, publicado cambios ni ejecutado migraciones en cPanel.
