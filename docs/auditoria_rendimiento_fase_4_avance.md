# Fase 4: avance de estabilidad y rendimiento

Estado: **incompleta**. Esta fase parte del [informe de fase 3](auditoria_rendimiento_fase_3_2026-12-01.md); sus métricas no se repiten aquí como si fueran nuevas mediciones.

## Reapertura ANS

Se reprodujo la falla anterior: la prueba usaba `SimpleTestCase` y simulaba el guardado, pero el guardado abre una transacción que esa clase prohíbe. Se sustituyó por una prueba con base temporal que crea un ticket, lo resuelve y cierra mediante el servicio, lo reabre y comprueba en la base tanto el estado y la limpieza de fechas como el evento de reapertura. No se modificaron las reglas ANS de la aplicación.

Resultado: `SMOKE_TEST_SQLITE=1 python manage.py test apps.tickets.test_ans_fase1_referencia` — 9 pruebas correctas. Archivo modificado: [test_ans_fase1_referencia.py](../apps/tickets/test_ans_fase1_referencia.py). No se requiere migración para este cambio.

## Cola durable: ejecución puntual por lotes

El comando [procesar_tareas](../apps/tickets/management/commands/procesar_tareas.py) acepta opcionalmente `--max-tareas` y `--limite-segundos`, para que una invocación programada procese varias tareas sin iniciar una nueva después del límite. El límite no interrumpe una tarea ya iniciada, por lo que no es un plazo máximo garantizado de ejecución. Sin opciones se conserva el comportamiento anterior de una tarea. No se cambian las reservas atómicas ni se reintentan resultados inciertos.

Las [pruebas del lote](../apps/tickets/test_cola_lotes.py) y las pruebas existentes de cola pasaron: 15 pruebas en SQLite. Se verificó con simulaciones el máximo, el fin de cola, el límite de tiempo y la compatibilidad predeterminada. No se midió capacidad real ni se comprobó el cron de producción. La opción no está activada automáticamente y no requiere migración.

La consulta de `--estado` también se agrupó: antes ejecutaba cinco conteos por estado y uno de tareas estancadas; ahora realiza dos consultas. Una prueba con datos sintéticos confirma los conteos, las dos consultas y que no se impriman los datos cifrados. La suite de cola ampliada pasó con 16 pruebas en SQLite. No hay medición de latencia comparable ni validación de esa consulta en MySQL/MariaDB.

Se añadieron dos pruebas de integración del lote: procesar dos correos simulados sin volver a enviarlos y conservar un resultado incierto en revisión mientras se procesa la siguiente tarea. Ambas pasaron en SQLite. Son pruebas secuenciales; no certifican exclusión entre procesos, entrega real ni funcionamiento del cron.

## Regresión ampliada

Una ejecución aislada en SQLite de módulos de códigos, cola, GLPI simulado, ANS, autoasignación, cambios de rol y Graph simulado terminó con **144 pruebas correctas**. Las dos pruebas de lote añadidas después pasaron por separado. También se amplió la comprobación de códigos sin historial y del límite de sufijo: las cuatro pruebas de códigos pasaron. Las pruebas no sustituyen validaciones de concurrencia en SQL Server o MySQL/MariaDB.

Una regresión posterior de `apps.accounts`, `apps.tickets`, `apps.notificaciones` y `apps.programador` terminó con **975 pruebas contabilizadas: 964 correctas y 11 omitidas**, sin fallos, en SQLite temporal. Se utilizó [un ejecutor optativo](../apps/tickets/test_runner_sin_red.py) que exige SQLite de prueba, usa un directorio temporal para archivos y bloquea `requests` y conexiones de socket en el proceso principal. Los subprocessos no heredan esas sustituciones, por lo que no se afirma un bloqueo de red a nivel del sistema operativo. La suite incluye pruebas simuladas y no equivale a una validación en producción.

Las 11 omisiones corresponden a ocho pruebas de concurrencia SQL Server, una de concurrencia ANS en motor real y las dos pruebas optativas de carga y medición local. La carga local se ejecutó después por separado: 20/20 respuestas 200 entre cuatro roles, cinco peticiones por rol, en 2,24 segundos; es solo una comprobación exploratoria, no una prueba de capacidad.

La medición optativa también se ejecutó por separado con 100 tickets y 100 muestras por vista, sin instrumentación de memoria:

| Vista | Media ms | p50 ms | p95 ms | p99 ms | Consultas |
|---|---:|---:|---:|---:|---:|
| Panel administrador | 105,85 | 100,38 | 133,81 | 148,70 | 48 |
| Accesos | 45,11 | 42,00 | 62,19 | 85,57 | 33 |
| Monitoreo administrador | 46,69 | 40,93 | 70,67 | 106,95 | 42 |
| Panel técnico | 69,42 | 64,23 | 88,25 | 103,30 | 42 |
| Mi panel punto de venta | 85,14 | 79,86 | 113,49 | 126,68 | 37 |

Estas cifras proceden del cliente de pruebas Django y no incluyen GLPI real ni renderizado en navegador. Las nueve pruebas que requieren motores reales siguen sin ejecutar.

## Pendientes críticos

- La generación de códigos sigue recorriendo el historial. Como mejora parcial, se cuenta el número de códigos durante ese mismo recorrido y se elimina el `COUNT` separado: la prueba reproducía 2 consultas antes y 1 después, incluyendo códigos externos y tickets eliminados. Pasaron 41 pruebas en SQLite ([casos específicos](../apps/tickets/test_codigo_consultas.py) y gráficos existentes). Este cambio no evita el recorrido ni establece una nueva garantía de concurrencia; tampoco hay medición comparable de latencia.
- Se inició una implementación **incompleta y no apta para despliegue**: [modelo](../apps/tickets/models.py), [migración 0055](../apps/tickets/migrations/0055_secuencia_consecutivo.py) y [servicio de reserva](../apps/tickets/services/consecutivos.py). La migración detecta duplicados y calcula la marca inicial; el servicio contempla SQLite fuera de transacciones y una conexión independiente para MySQL. Siete pruebas iniciales pasaron: cinco con SQLite y dos con MySQL simulado. El servicio **no está conectado a la creación de tickets**; faltan SQL Server, validación de migración y concurrencia en motores reales, y tratar importaciones y transacciones externas. No se han probado MySQL/MariaDB ni SQL Server y no se debe aplicar esta migración en producción. En MySQL el DDL puede no revertirse automáticamente si la inicialización falla: se requiere preflight, copia y plan de recuperación antes de cualquier despliegue.
- Avance posterior: las migraciones experimentales [0055](../apps/tickets/migrations/0055_secuencia_consecutivo.py) a [0061](../apps/tickets/migrations/0061_secuencia_nativa_sqlserver.py) separan comprobaciones, tabla, inicialización, campo, relleno, índice único y secuencia nativa SQL Server. El índice de MySQL es no filtrado y los de SQLite, SQL Server y PostgreSQL son filtrados para valores no nulos. MySQL/MariaDB y SQL Server solo tienen pruebas simuladas; no se probaron sus motores reales. La secuencia SQL Server requiere permiso de creación en el esquema `dbo`, aún no verificado. **No desplegar ni considerar completada la etapa.**
- El POST de [Mi panel, portal y formulario compartido](../apps/tickets/views.py), el formulario con `commit=True`, el servicio de creación por lotes y los comandos de datos de prueba preparan una reserva antes del guardado. Las vistas excluyen la reserva de `ATOMIC_REQUESTS` y, si esa opción estaba activa, abren una transacción de negocio después de reservar; SQLite rechaza una transacción externa incompatible. Las pruebas locales cubren altas de tres roles, portal y Mi panel, lotes, comando de carga simulado, rollback y conservación de reservas. Los envíos externos y parte de la autoasignación se simularon. **`Ticket.save()` y otras vías directas todavía permiten usar el generador anterior o insertar códigos explícitos sin consecutivo**, de modo que no hay garantía global. No autorizar despliegue.
- Regresión de esta integración en SQLite: 95 pruebas seleccionadas pasaron (altas, ANS, roles, autoasignación y GLPI simulado); posteriormente pasaron por separado ocho pruebas del formulario/lote, una de `ATOMIC_REQUESTS` y 23 de vinculación GLPI, Graph y cola. Algunas pruebas usan simulaciones; no se suman los resultados porque hay solapamiento. La suite de 975 de una etapa anterior no se ha repetido con estos cambios.
- Una prueba adicional pasó creando consecutivamente desde portal, Mi panel, formulario directo y servicio por lotes, con prefijos diferentes y el generador anterior interceptado. Es una prueba secuencial en SQLite, no una prueba de concurrencia ni cobertura de escrituras externas a la aplicación.

### Recuperación de migraciones experimentales

Antes de cualquier futuro despliegue se requiere detener todos los escritores, ejecutar el diagnóstico de duplicados, tomar y verificar una copia de seguridad y ensayar sobre una copia aislada. En MySQL/MariaDB el DDL puede confirmarse aun cuando falle la migración: si ocurre, no repetir ni usar `--fake` automáticamente. Comparar `django_migrations` con la tabla, columna e índice reales, sus definiciones y los datos inicializados; un administrador debe decidir si restaurar la copia o reconciliar el estado exacto bajo mantenimiento. No reactivar escritores hasta verificar contador, restricciones y compatibilidad. Este procedimiento es preventivo y todavía no se ha ensayado en cPanel.

Las migraciones experimentales están divididas así: 0055 comprueba duplicados y crea la tabla; 0056 inicializa el contador; 0057 repite la comprobación; 0058 añade el campo; 0059 rellena códigos verificables; 0060 crea el índice único; 0061 crea la secuencia nativa en SQL Server. Mantener detenidos también los cron y procesos antiguos durante toda la migración: si se escriben tickets entre inicialización y activación, la marca puede quedar desactualizada. Antes de reintentar un fallo hay que identificar exactamente qué operación quedó aplicada. Una reversión tras emitir nuevos números no debe hacerse restaurando una copia antigua sin reconciliar los consecutivos emitidos, pues podría reutilizarlos. No existe todavía un procedimiento de reconciliación automatizado ni se ha verificado el esquema `dbo`; **no ejecutar estas migraciones en producción**.
- Se ampliaron las pruebas del comportamiento vigente: formatos históricos, elementos eliminados, códigos externos, límites, duplicados explícitos y rollback; siete casos pasaron en SQLite. No son una prueba de concurrencia.
- Se comprobó una decisión funcional necesaria antes de sustituir el algoritmo: si el único ticket tiene código `DG-BO-0005`, el siguiente candidato es `DG-BO-0006`; tras borrar físicamente ese ticket, el algoritmo actual propone `DG-BO-0001`. Un contador monotónico que nunca retroceda cambiaría ese comportamiento. La prueba de caracterización adicional pasó en SQLite. El usuario autorizó expresamente una secuencia monotónica sin reutilización; su implementación y validación siguen pendientes.
- Otra prueba demuestra que dos generaciones antes de guardar pueden producir `DG-BO-0001` y `DG-ME-0001`: la unicidad de la cadena completa no impide repetir el consecutivo entre prefijos. Es una reproducción secuencial de la ventana de carrera, no una prueba de concurrencia en base real. La suite específica suma nueve pruebas correctas en SQLite.
- Se añadió el comando de solo lectura [diagnosticar_consecutivos](../apps/tickets/management/commands/diagnosticar_consecutivos.py), que cuenta códigos no reconocidos y detecta sufijos repetidos entre prefijos, incluidos tickets eliminados. El diagnóstico sí recorre el historial: es una comprobación puntual previa a una migración, no una solución del generador. El argumento `--max-ejemplos 0` oculta identificadores; la salida predeterminada muestra hasta 20 grupos y 20 identificadores por grupo. Las pruebas del comando y de códigos sumaron 12 resultados correctos en SQLite; no se ejecutó contra producción.
- La sincronización automática inicial de GLPI sigue siendo síncrona; no se ha implementado su traslado a la cola durable ni verificado un cron de cPanel.
- Falta validar recuperación, reintentos y prevención de duplicados en los motores y el hosting reales; no se debe asumir que la existencia del código de cola demuestra que el cron esté activo.
- No se han realizado en esta fase pruebas de carga en los dos motores ni mediciones de navegador autenticado. Las mediciones siguientes son locales y no demuestran una mejora causal de rendimiento.
- Quedan por revisar las áreas, vistas, recursos y pruebas de regresión especificadas en la solicitud. Las mediciones y hallazgos anteriores están en el informe de fase 3.

## Percentiles locales

Línea base del generador actual, medida con [una prueba optativa](../apps/tickets/test_codigo_benchmark.py), SQLite temporal, códigos sintéticos explícitos y 100 invocaciones de `_generar_codigo` por tamaño. No incluye el guardado del ticket, otras operaciones de la petición ni latencia de red:

| Historial | Media ms | p50 ms | p95 ms | p99 ms | CPU ms | Consultas |
|---|---:|---:|---:|---:|---:|---:|
| 100 | 0,388 | 0,339 | 0,733 | 0,952 | 0,469 | 1 |
| 1.000 | 1,462 | 1,436 | 1,754 | 2,142 | 1,250 | 1 |
| 10.000 | 16,237 | 13,273 | 38,381 | 46,610 | 16,250 | 1 |

La línea base confirma el costo creciente en este conjunto sintético, pero no demuestra una mejora posterior ni estima producción; los códigos de prueba no reproducen la mezcla histórica real.

Se amplió [la medición local](../apps/tickets/test_benchmark_vistas.py) para calcular p50, p95 y p99 con rango más cercano. Con 100 tickets sintéticos, 100 peticiones por vista, SQLite temporal, test client de Django, sin red externa y sin instrumentación de memoria:

| Vista | Media ms | p50 ms | p95 ms | p99 ms | Consultas |
|---|---:|---:|---:|---:|---:|
| Panel administrador | 98,91 | 96,69 | 118,55 | 128,35 | 48 |
| Accesos | 44,37 | 40,33 | 66,65 | 81,49 | 34 |
| Monitoreo administrador | 40,10 | 38,46 | 48,40 | 51,62 | 42 |
| Panel técnico | 65,23 | 61,23 | 76,53 | 88,50 | 42 |
| Mi panel punto de venta | 77,84 | 74,51 | 94,38 | 106,30 | 37 |

Los tickets sintéticos no reproducen la distribución real de datos; estas cifras no incluyen GLPI real, Passenger, navegación ni renderizado de navegador. Con solo 100 muestras el p99 tiene alta incertidumbre. La ausencia de instrumentación de memoria se indica como `no_medido`, no como cero.

Tras esa serie, Accesos pasó a reutilizar únicamente dentro de cada petición el resultado de comprobar si GLPI está habilitado. Una prueba reprodujo dos llamadas antes y una después; con 100 tickets, una comprobación de dos muestras registró 33 consultas frente a las 34 de la tabla. No se atribuye una mejora de latencia a esa muestra pequeña. Las seis pruebas de Accesos/GLPI simulado pasaron. Este cambio no elimina la sincronización síncrona.

Una repetición posterior con 100 tickets y 100 muestras de Accesos registró 33 consultas, media 41,29 ms, p50 39,28 ms, p95 51,31 ms y p99 61,83 ms; la serie previa registró 34 consultas y media 44,37 ms. La carga local no estaba controlada, por lo que la diferencia de tiempo no se atribuye causalmente al cambio.

Durante la serie de 10.000 tickets se observó una muestra puntual de 240.934.912 bytes de memoria residente del proceso Python de pruebas (aproximadamente 229,8 MiB). Incluye el entorno de pruebas; no es un pico ni una medición de Passenger.

Con 1.000 tickets, bajo las mismas condiciones y con otras 100 peticiones por vista:

| Vista | Media ms | p50 ms | p95 ms | p99 ms | Consultas |
|---|---:|---:|---:|---:|---:|
| Panel administrador | 332,98 | 330,12 | 368,25 | 396,35 | 50 |
| Accesos | 43,31 | 40,93 | 54,95 | 64,00 | 34 |
| Monitoreo administrador | 57,68 | 52,84 | 75,11 | 117,23 | 42 |
| Panel técnico | 180,60 | 172,96 | 216,88 | 234,08 | 42 |
| Mi panel punto de venta | 246,16 | 241,17 | 280,11 | 304,68 | 39 |

Serie de 10.000 tickets, 100 muestras por vista y las mismas limitaciones. Comenzó antes del último cambio de la comprobación GLPI en Accesos:

| Vista | Media ms | p50 ms | p95 ms | p99 ms | Consultas |
|---|---:|---:|---:|---:|---:|
| Panel administrador | 2.917,26 | 2.888,73 | 3.125,39 | 3.210,39 | 86 |
| Accesos | 89,14 | 84,02 | 111,53 | 142,45 | 34 |
| Monitoreo administrador | 188,00 | 183,04 | 207,01 | 228,63 | 42 |
| Panel técnico | 1.414,99 | 1.402,36 | 1.525,36 | 1.582,85 | 60 |
| Mi panel punto de venta | 2.076,32 | 2.020,18 | 2.392,74 | 2.917,83 | 75 |

## Checklist antes de desplegar

- [ ] Completar la integración del generador y el campo único; probar migración con datos históricos, colisiones, concurrencia y reversión segura en bases aisladas de ambos motores. La migración 0055 actual es experimental y no debe desplegarse.
- [ ] Implementar la sincronización GLPI durable, comprobar idempotencia, reservas, fallos y recuperación, y confirmar el programador de cPanel antes de activarla.
- [ ] Ejecutar regresión completa, pruebas de roles, rendimiento y concurrencia en entornos aislados; medir servidor y navegador por separado.
- [ ] Revisar copias de seguridad, migraciones, configuración Passenger/WhiteNoise y plan de reversión. No desplegar los pendientes como si estuvieran validados.
