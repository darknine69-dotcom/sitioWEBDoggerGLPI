# Cierre de regresión SQLite

- Suite general: **1.044 pruebas**, 1.024 aprobadas, 0 fallos, 0 errores y 20 omisiones; salida 0.
- Duración de pruebas Django: 1.232,607 segundos; duración total del proceso: 1.239,33 segundos.
- Los 99 módulos del inventario tienen resultado individual con salida 0. Algunas pruebas de esos módulos están omitidas según el motor o la configuración.
- Salidas completas: [suite general](./regresion_modulos_sqlite/suite_final.log), [código de salida y duración](./regresion_modulos_sqlite/suite_final.json), [inventario](./regresion_modulos_sqlite/inventario.json) y registros por módulo en el mismo directorio.
- Las 20 omisiones corresponden a 8 pruebas de concurrencia SQL Server, 8 específicas de MySQL, una prueba ANS con base aislada y opt-in, y tres pruebas optativas de benchmark o carga. El benchmark de códigos con 100 tickets se ejecutó de forma independiente en una fase anterior.
- `manage.py check`: sin problemas. `manage.py makemigrations --check --dry-run`: sin cambios detectados. Ambos con SQLite aislado.

## Correcciones

Los fixtures de los 14 módulos pendientes se adaptaron al servicio de creación vigente cuando representan tickets nuevos. Los casos que prueban códigos HD históricos conservan esos códigos mediante modelos históricos de migración. Se corrigió el cierre de respuestas de archivo en la prueba de chat y una prueba de rollback que podía capturar el error equivocado. No se modificaron las protecciones de consecutivo, ANS o permisos.

## Alcance y pendientes

La validación se ejecutó en SQLite, sin publicar cambios ni intervenir producción. No acredita concurrencia, migraciones ni bloqueo en MySQL/MariaDB o SQL Server reales. Esas validaciones y las integraciones externas permanecen independientes del cierre SQLite. Los cambios visuales preexistentes no se incluyeron.
