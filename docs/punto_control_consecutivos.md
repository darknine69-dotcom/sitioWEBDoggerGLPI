# Punto de control local: consecutivos y estabilización

**Estado: desarrollo detenido a solicitud; no aprobado para producción.** Este punto de control conserva trabajo en curso, no certifica una integración completa.

## Funcionalidad y comprobaciones

- En SQLite aislado se verificó el alta desde formularios de creación y Django Admin, reserva persistente, lote con rollback, edición AJAX, aislamiento de zona en pruebas y restauración. Se verificaron en navegador un inicio y cierre de sesión, alta, seguimiento, asignación manual, resolución, papelera y restauración con datos ficticios. Algunas operaciones se verificaron con sesión técnica, no con todos los roles.
- Se corrigió el seguimiento AJAX que enviaba una URL incorrecta por la colisión del nombre `action` del formulario.
- En una ejecución aislada pasaron 33 pruebas de Admin, creación, Mi panel, lotes y reservas; en otra pasaron 10 de edición y zonas. Se solapan con otros bloques: no sumarlas como total de suite. Hubo además bloques previos documentados en `cierre_integracion_consecutivos.md`.
- Las últimas comprobaciones registradas de Django `check` y `makemigrations --check --dry-run` finalizaron correctamente en SQLite aislado.

## Pendientes y riesgos

- La suite general no terminó con resultado recuperable. Numerosos fixtures y pruebas antiguas usan altas directas o hacen referencia al generador eliminado; son pendientes de estabilización, no se han aprobado.
- No están verificados todos los recorridos, todos los permisos ni todas las integraciones. La protección ORM no impide SQL directo ni código Python arbitrario. La capacidad interna y las migraciones requieren revisión y pruebas adicionales en motores reales.
- Las migraciones nuevas son `tickets.0055` a `tickets.0062`. No se comprobó su estado en producción; no reescribirlas ni aplicarlas sin comprobar historial, duplicados, respaldo y recuperación ante DDL parcial.
- Pendiente antes de despliegue: validar migración e históricos, unicidad, rollback, concurrencia y autoasignación en MySQL/MariaDB aislado; validar SQL Server real independientemente; comprobar Graph y GLPI con entornos autorizados. SQLite y mocks no prueban concurrencia en esos motores.
- No se autoriza despliegue ni se modificó producción o cPanel. Las capturas y registros detallados permanecen fuera del commit local para evitar incluir datos o rutas sensibles; sus resultados citados proceden de archivos locales.

## Dependencias

No hay cambios en `requirements.txt`. Para MySQL/MariaDB se declara PyMySQL; para SQL Server, `mssql-django` y `pyodbc` aparecen comentados como dependencias locales, por lo que su instalación y compatibilidad deben verificarse en el entorno de prueba. Django y las demás dependencias siguen las versiones del archivo existente.

## Archivos del punto de control

El inventario a continuación usa `M` para modificado y `A` para agregado respecto a la base Git. No se incluyen credenciales, bases de datos, capturas ni registros de ejecución; no hay archivos eliminados.

```text
M	apps/accounts/test_cambio_rol.py
M	apps/notificaciones/test_graph_simulado.py
M	apps/tickets/admin.py
M	apps/tickets/context_processors.py
M	apps/tickets/forms.py
M	apps/tickets/management/commands/carga.py
A	apps/tickets/management/commands/diagnosticar_consecutivos.py
M	apps/tickets/management/commands/procesar_tareas.py
M	apps/tickets/management/commands/seed_prueba.py
A	apps/tickets/migrations/0055_secuencia_consecutivo.py
A	apps/tickets/migrations/0056_inicializar_secuencia.py
A	apps/tickets/migrations/0057_comprobar_consecutivos.py
A	apps/tickets/migrations/0058_campo_consecutivo_global.py
A	apps/tickets/migrations/0059_poblar_consecutivos.py
A	apps/tickets/migrations/0060_indice_consecutivo_global.py
A	apps/tickets/migrations/0061_secuencia_nativa_sqlserver.py
A	apps/tickets/migrations/0062_reserva_consecutivo.py
M	apps/tickets/models.py
A	apps/tickets/services/consecutivos.py
M	apps/tickets/services/motor_ans.py
M	apps/tickets/services/transiciones_ans.py
M	apps/tickets/test_actividad_punto.py
M	apps/tickets/test_actividad_registro.py
M	apps/tickets/test_actividad_zona.py
A	apps/tickets/test_admin_consecutivos.py
M	apps/tickets/test_alcance_punto_supervisor.py
A	apps/tickets/test_alta_directa_segura.py
M	apps/tickets/test_alta_ticket.py
M	apps/tickets/test_ans_consistencia_motor.py
M	apps/tickets/test_ans_fase1_referencia.py
M	apps/tickets/test_ans_fase2.py
A	apps/tickets/test_benchmark_vistas.py
A	apps/tickets/test_carga_aislada.py
A	apps/tickets/test_codigo_benchmark.py
A	apps/tickets/test_codigo_consultas.py
M	apps/tickets/test_cola_durable.py
A	apps/tickets/test_cola_lotes.py
A	apps/tickets/test_crear_ticket_consecutivos.py
A	apps/tickets/test_diagnostico_consecutivos.py
A	apps/tickets/test_edicion_servicio.py
A	apps/tickets/test_helpers.py
A	apps/tickets/test_inmutabilidad_consecutivo.py
A	apps/tickets/test_lote_consecutivos.py
A	apps/tickets/test_mi_panel_consecutivos.py
M	apps/tickets/test_monitoreo_zonas.py
M	apps/tickets/test_motor_ans_historial.py
M	apps/tickets/test_panel_mis_solicitudes.py
M	apps/tickets/test_papelera_usuario.py
A	apps/tickets/test_rendimiento_calificacion.py
A	apps/tickets/test_rendimiento_contadores.py
A	apps/tickets/test_rendimiento_dashboard_mes.py
A	apps/tickets/test_rendimiento_glpi_ajax.py
A	apps/tickets/test_reserva_consecutivo.py
A	apps/tickets/test_reserva_identificada.py
M	apps/tickets/test_resolucion_contadores.py
A	apps/tickets/test_runner_sin_red.py
M	apps/tickets/test_zonas_observador.py
M	apps/tickets/views.py
M	apps/tickets/views_monitoreo.py
M	config/graph_email_backend.py
A	docs/cierre_integracion_consecutivos.md
A	docs/punto_control_consecutivos.md
A	docs/revision_independiente_consecutivos.md
A	scripts/diagnostico_cpanel_rendimiento.py
M	scripts/manual_captura_demo.py
M	static/css/contraste-roles-claro.css
M	static/css/menu-layout.css
M	static/js/chat-widget.js
M	templates/base.html
M	templates/tickets/detalle.html
M	templates/tickets/usuarios.html
```
