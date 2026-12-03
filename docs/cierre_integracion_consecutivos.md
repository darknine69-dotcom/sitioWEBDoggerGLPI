# Integración del consecutivo global: avance, no cierre

## Edición y zonas del observador

- `test_edicion_servicio` verifica edición AJAX por el propietario, rechazo 404 a otro usuario y preservación de código, consecutivo e instantánea ANS.
- `test_zonas_observador` utiliza el servicio real mediante el helper y `TransactionTestCase`; incluye la prueba de zona ajena y sus tickets.
- Bloque de ambos módulos en SQLite aislado: 10 pruebas aprobadas, 0 fallidas, 0 omitidas; salida 0; 26,27 s totales. Ver `cierre_edicion_zonas.stderr.txt` y `cierre_edicion_zonas.resultado.txt`.
- Django `check` y `makemigrations --check --dry-run` finalizaron con salida 0. La suite completa y otros fixtures no se han recuperado; no se declara terminada la integración local.

## Ciclo funcional local adicional

- En SQLite aislado con autoasignación desactivada, desde la sesión técnica se asignó manualmente `DG-BO-0002`, se cambió a en progreso y se marcó resuelto; la base confirmó estado cerrado, fechas de resolución y cierre, eventos ANS y consecutivo 2.
- Desde la misma sesión se envió a la papelera y se restauró; la base confirmó que volvió al gestor activo conservando código, consecutivo, asignación y fechas.
- Con cliente Django y sesión ficticia de observador, el acceso al detalle de staff y la modificación de estado devolvieron 403; el estado y consecutivo permanecieron intactos. No se verificó la visualización desde su propia zona.
- `manage.py check` y `makemigrations --check --dry-run`, SQLite aislado: salida 0. No se modificó `select_for_update`. Quedan pendientes edición, pruebas amplias, validación externa y regresiones conocidas de fixtures.

## Seguimiento técnico en navegador

- En la base aislada, la cuenta técnica inició sesión y abrió `DG-BO-0002`. El envío de seguimiento fallaba con HTTP 404 porque `formComentario.action` resolvía al campo HTML llamado `action`, no a la URL del formulario.
- Se corrigió `templates/tickets/detalle.html` usando `getAttribute("action")` y la URL actual cuando no existe atributo. Tras reiniciar para recargar la plantilla, Playwright envió el seguimiento; la base confirmó un comentario y conservó el código y consecutivo 2.
- La autoasignación real no se validó: `asignar_ticket` rechaza el motor activo cuando el backend no admite `select_for_update`; SQLite no ofrece esa capacidad. No se simuló el bloqueo como una validación real.
- Siguen pendientes el ciclo completo, asignación manual, observador, papelera, fixtures y regresión general. No se considera listo para producción.

## Operaciones en navegador con datos ficticios

- En el servidor SQLite aislado se inició sesión desde el formulario como punto de venta y se creó una incidencia. La interfaz mostró `DG-BO-0002`, estado abierto, aviso de creación y técnico pendiente. En la base aislada se comprobó consecutivo 2, instantánea ANS existente y reserva consumida. Posteriormente se cerró sesión desde el menú de perfil.
- No se ha verificado en esta ejecución el ciclo completo ni las operaciones de administrador, técnico y observador. La falta de asignación en el escenario ficticio no valida ni invalida la autoasignación. GLPI estaba deshabilitado y el correo en memoria.
- Se repitió el bloque de Admin, creación, Mi panel, lotes y reservas: 33 pruebas aprobadas, 0 fallos, 0 omitidas; salida 0, 22,27 s totales. Ver `operaciones_aisladas.stderr.txt` y `operaciones_aisladas.resultado.txt`. Varias dependencias se simulan.
- Sigue sin completarse la regresión general y no corresponde declarar cerrado el desarrollo local.

## Comprobación local visual aislada

- Se migró una base SQLite nueva en un directorio temporal y se crearon cuatro cuentas y un ticket ficticios. La instancia usó correo en memoria y GLPI deshabilitado; no se conectó a producción.
- Se corrigió `scripts/manual_captura_demo.py`, cuyo `get_or_create` de tickets eludía el servicio actual; ahora utiliza `crear_ticket_con_reserva`.
- Playwright abrió vistas seleccionadas de administrador, técnico, observador y punto de venta y guardó 35 capturas en `capturas_estabilizacion/`. Se comprobó el estado HTTP y se abrió el modal de nueva cuenta; esto no prueba todas las acciones, permisos ni transiciones de tickets.
- Bloque de Admin, creación, Mi panel, lotes y reservas: 33 pruebas aprobadas, 0 fallidas, 0 omitidas; SQLite aislado; salida 0; 22,29 s totales. Registros: `estabilizacion_visual.stderr.txt` y `estabilizacion_visual.resultado.txt`. Algunas integraciones se simulan.
- Django `check` y `makemigrations --check --dry-run`: salida 0, sin problemas detectados ni nuevas migraciones.
- Pendientes críticos: probar acciones completas de los cuatro roles, adaptar restantes fixtures y completar suite general; validar servicios reales y motores externos por separado. No se declara lista para producción.

## Alta desde Django Admin

- `TicketAdmin` confirma y consume la reserva antes de la transacción de Django Admin y ejecuta la inserción, relaciones y auditoría dentro de la transacción del formulario. Las vistas de entrada se excluyen de `ATOMIC_REQUESTS` para permitir la reserva previa. Un formulario inválido puede consumir un número, lo cual deja un salto permitido.
- Pruebas HTTP con cliente Django y SQLite aislado: creación con `ATOMIC_REQUESTS`, edición sin nueva reserva y fallo de `save_related` con rollback del ticket y reserva conservada. Tras el ajuste del alias, 3 pruebas aprobadas, 0 fallidas, 0 omitidas; salida 0; 2,103 s de pruebas.
- Bloque Admin, creación, Mi panel y lotes: 22 pruebas aprobadas, salida 0, 20,28 s totales, antes del ajuste menor de propagación del alias; registros `estabilizacion_admin.stderr.txt` y `estabilizacion_admin.resultado.txt`.
- `manage.py check` y `makemigrations --check --dry-run` con `SMOKE_TEST_SQLITE=1`: salida 0. No se ejecutó navegador ni regresión general completa; las validaciones de motores externos siguen pendientes.

## Estabilización de los flujos de creación

- Se adaptaron los mocks obsoletos en `test_crear_ticket_consecutivos.py` para detectar iteración del historial usando el queryset actual, sin restaurar el generador eliminado.
- Bloque `test_crear_ticket_consecutivos`, `test_mi_panel_consecutivos` y `test_lote_consecutivos`: 19 pruebas aprobadas, 0 fallidas, 0 omitidas; salida 0; 19,21 s totales. Evidencia: `estabilizacion_flujos.stderr.txt` y `estabilizacion_flujos.resultado.txt`. Autoasignación, sincronización y notificaciones se simulan en varios casos y no constituyen validación integral de esos servicios.
- Nota histórica: el bloqueo del alta en Django Admin se corrigió y probó en la sección posterior «Alta desde Django Admin». La suite general, navegador y demás roles y flujos siguen pendientes; no se declara lista para producción.

## Estabilización: consistencia ANS

- `test_ans_consistencia_motor` utiliza el helper y una clase transaccional adecuada para reservas confirmadas en SQLite; conserva las comprobaciones de motor, indicadores, reportes y estados.
- Bloque `test_ans_consistencia_motor`, `test_alta_directa_segura` y `test_reserva_consecutivo`: 21 pruebas aprobadas, 0 fallidas, 0 omitidas; salida 0; duración total 10,18 s. Evidencia: `estabilizacion_bloque_ans.stderr.txt` y `estabilizacion_bloque_ans.resultado.txt`.
- No se ha terminado la adaptación de fixtures, la suite general ni la validación funcional de todos los roles. Algunos tests crean tickets dentro de transacciones y requieren adaptar el límite transaccional antes de usar el servicio real. No se ha validado producción ni motores externos.

## Recuperación adicional de fixtures

- `test_alcance_punto_supervisor` y `test_resolucion_contadores` usan `crear_ticket_prueba` y `TransactionTestCase` para confirmar reservas en SQLite: 4 pruebas aprobadas, 0 fallos y 0 omitidas; salida 0; 17,21 s totales. Ver `recuperacion_supervisor.stderr.txt` y `recuperacion_supervisor.resultado.txt`.
- La suite general anterior no generó el archivo de resultado ni un resumen final recuperable. Su salida parcial `suite_inventario_global.stderr.txt` contiene errores, pero no permite contabilizar pruebas ni atribuir todas las causas.
- Siguen pendientes numerosos fixtures, módulos y la suite general. No se ha completado el inventario ni la validación local.

## Inventario y recuperación de fixtures

- Se identificaron llamadores de prueba que usan `Ticket.objects.create()`, referencias al generador eliminado y pruebas basadas en `TestCase` con transacciones incompatibles con reservas confirmadas en SQLite. El inventario no está completamente clasificado.
- Se añadió `apps/tickets/test_helpers.py`, que crea tickets mediante el servicio real; se adaptaron los módulos de actividad de punto, zona y registro a `TransactionTestCase` y al helper. Se ejecutaron 6 pruebas: 6 aprobadas, 0 fallidas, 0 omitidas, tiempo de pruebas 8,513 s, salida 0.
- Se inició la suite general con base SQLite aislada y salida persistente en `suite_inventario_global.stdout.txt` y `suite_inventario_global.stderr.txt`. Todavía no existe un resultado definitivo; no se dispone de un total fiable de aprobadas, fallidas u omitidas.
- No se ha recuperado la suite completa, ni se han verificado todos los flujos ni motores externos. No listo para producción.

## Recuperación de pruebas posterior

- `test_reserva_consecutivo`: 11 aprobadas, 0 fallidas, 0 omitidas; salida 0; 10,16 s de ejecución total. Las pruebas de migración usan el modelo histórico para representar códigos históricos y vuelven a la migración 0062. Detalle: `recuperacion_reservas.stderr.txt` y `recuperacion_reservas.resultado.txt`.
- `test_alta_directa_segura`, `test_mi_panel_consecutivos`, `test_lote_consecutivos`: 19 aprobadas, 0 fallidas, 0 omitidas; salida 0; 14,19 s de ejecución total. Detalle: `recuperacion_altas_corregido.stderr.txt` y `recuperacion_altas_corregido.resultado.txt`.
- Antes de corregir los mocks obsoletos y el punto de fallo del lote, este bloque tuvo 1 fallo y 3 errores; evidencia: `recuperacion_altas.stderr.txt`.
- Pendientes: adaptación de los demás fixtures y referencias obsoletas, ejecución de los demás bloques y suite general, verificación de todos los flujos legítimos y validaciones externas de MySQL/MariaDB y SQL Server.

La implementación local no está cerrada ni lista para producción.

## Cambios de esta ejecución

- `apps/tickets/services/consecutivos.py`: el constructor de capacidad exige la clave interna de emisión.
- `apps/tickets/test_alta_directa_segura.py`: pruebas de construcción directa y transferencia de capacidad.

## Verificaciones locales

- `manage.py test apps.tickets.test_alta_directa_segura --testrunner=apps.tickets.test_runner_sin_red.RunnerSinRed --noinput` con `SMOKE_TEST_SQLITE=1`: 7 pruebas aprobadas, 0 fallidas, 0 omitidas; tiempo de pruebas 0,201 s; salida 0.
- `manage.py check` con SQLite aislado: salida 0, sin problemas.
- `manage.py makemigrations --check --dry-run` con SQLite aislado: salida 0, sin cambios detectados.
- `manage.py test apps.tickets.test_reserva_consecutivo --testrunner=apps.tickets.test_runner_sin_red.RunnerSinRed --noinput` con SQLite aislado: salida 1; módulo no importable porque todavía referencia `preparar_codigo_ticket`, eliminado en la fase anterior. No se ejecutaron las pruebas de ese módulo.

## Pendientes críticos

Numerosos fixtures y pruebas siguen usando la creación directa y el generador eliminado. No se ha ejecutado la suite completa ni se ha verificado cada flujo real. La preparación interna todavía devuelve capacidades a otro servicio interno; no se ha demostrado el encapsulamiento solicitado ni la ausencia de vías de evasión. Falta validar alias, alteraciones, reinicio y concurrencia con los motores reales. No se verificó el comportamiento de SQL externo o Python arbitrario; las barreras ORM no lo impiden.

No se han ejecutado migraciones en producción ni en cPanel. No hay autorización para despliegue.
