# Auditoría de rendimiento: fase 3 (avance)

Este documento registra trabajo parcial; no implica que la tercera fase esté completa.
La referencia anterior es [la auditoría del 1 de diciembre](auditoria_rendimiento_2026-12-01.md).

## Método y límites

Mediciones locales con Django test client, SQLite temporal, cuatro cuentas sintéticas y 100 tickets creados mediante el modelo; red HTTP simulada como no disponible. Los tickets usan principalmente valores predeterminados y no reproducen una distribución real de estados, categorías o historiales. No representan SQL Server, MySQL, el navegador, Passenger ni producción. Se ejecutaron 100 peticiones por vista, después de calentamiento, sin instrumentación de memoria; media y p95 son milisegundos por petición. Las consultas se contaron en una petición instrumentada separada para cada vista. El CPU es tiempo de proceso por petición, no porcentaje de ocupación. Las mediciones se realizaron en momentos distintos en una estación compartida, por lo que no permiten atribuir causalidad a las variaciones de tiempo.

| Vista y rol | SQL antes → después | Media antes → después (ms) | p95 antes → después (ms) | CPU antes → después (ms) |
|---|---:|---:|---:|---:|
| Panel administrador | 64 → 58 | 126,55 → 139,61 | 158,66 → 193,16 | 124,69 → 137,81 |
| Accesos administrador | 40 → 40 | 44,78 → 55,90 | 58,65 → 78,40 | 44,38 → 54,84 |
| Monitoreo administrador | 45 → 45 | 51,07 → 59,81 | 75,32 → 86,73 | 50,31 → 59,06 |
| Panel técnico | 46 → 42 | 78,66 → 81,13 | 115,23 → 124,66 | 78,28 → 80,16 |
| Mi panel punto de venta | 39 → 39 | 84,26 → 93,60 | 101,90 → 118,76 | 83,91 → 93,12 |

La reducción medida de consultas es 9,38 % y 8,70 % respectivamente para los paneles administrador y técnico, con ese conjunto de datos. No se ha demostrado una reducción de latencia: incluso las vistas sin cambios variaron entre las ejecuciones. Los resultados no miden el coste real de GLPI, pues la red estaba simulada.

Con 1.000 tickets sintéticos, en el estado posterior, 100 muestras sin instrumentación de memoria:

| Vista y rol | SQL | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 64 | 472,75 | 574,00 | 468,91 |
| Accesos administrador | 40 | 52,09 | 68,86 | 51,56 |
| Monitoreo administrador | 45 | 66,00 | 88,40 | 65,31 |
| Panel técnico | 42 | 210,29 | 269,73 | 208,91 |
| Mi panel punto de venta | 41 | 278,00 | 345,52 | 276,25 |

No se dispone de una línea base previa equivalente con 1.000 tickets, por lo que no se calcula mejora para ese tamaño. Las consultas de ANS se dividen en lotes de hasta 500 identificadores; por eso el número de consultas depende del tamaño.

Repetición posterior con 1.000 tickets y 100 muestras por vista:

| Vista | SQL de la etapa anterior → posterior | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 64 → 56 | 388,62 | 434,44 | 386,09 |
| Accesos administrador | 40 → 34 | 46,02 | 56,82 | 45,78 |
| Monitoreo administrador | 45 → 42 | 56,36 | 67,44 | 55,62 |
| Panel técnico | 42 → 42 | 183,69 | 211,09 | 182,97 |
| Mi panel punto de venta | 41 → 39 | 251,91 | 281,04 | 250,31 |

La columna anterior corresponde a una etapa intermedia, no a una línea base anterior a todas las modificaciones. En ella, las consultas se redujeron 12,5 % en el panel administrador, 15 % en Accesos, 6,67 % en Monitoreo y 4,88 % en Mi panel. Los tiempos no se atribuyen causalmente a los cambios.

Una optimización posterior comparte la misma instantánea ANS con el resumen de técnicos y la lista de atención. Con 1.000 tickets y 100 muestras del panel administrador, las consultas pasaron de 56 a 50 (10,71 % menos); la media observada pasó de 388,62 a 344,74 ms y el p95 de 434,44 a 391,27 ms. No se puede atribuir la diferencia temporal exclusivamente al cambio por variaciones de la estación.

En un experimento posterior se evitó repetir el cálculo cuando la evidencia estaba verificada. Una serie equivalente registró 50 consultas, media 356,08 ms, p95 424,98 ms y CPU 353,28 ms/petición. Como no se demostró una mejora de latencia ni de CPU, el microajuste se descartó; el código conserva los cálculos separados.

Con 5.000 tickets sintéticos, después de las dos primeras optimizaciones ANS y antes de agrupar los contadores mensuales, 100 muestras sin instrumentación de memoria:

| Vista y rol | SQL | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 112 | 2.095,26 | 2.591,41 | 2.077,50 |
| Accesos administrador | 40 | 85,18 | 121,21 | 84,06 |
| Monitoreo administrador | 45 | 146,37 | 187,96 | 145,16 |
| Panel técnico | 50 | 917,19 | 1.127,52 | 907,50 |
| Mi panel punto de venta | 57 | 1.349,06 | 1.658,54 | 1.335,78 |

No hay línea base previa de ese tamaño. La prueba confirma un problema de escalabilidad pendiente, no una mejora de latencia. Tras agrupar los contadores mensuales, una comprobación de dos peticiones con 100 tickets redujo las consultas del panel administrador de 58 a 52; esa comprobación no constituye una medición final de latencia.

Repetición con 5.000 tickets y 100 muestras por vista después de las optimizaciones de ANS, contadores y Monitoreo:

| Vista | Consultas etapa anterior → posterior | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 112 → 96 | 1.694,98 | 1.901,97 | 1.685,62 |
| Accesos administrador | 40 → 34 | 64,91 | 86,92 | 64,53 |
| Monitoreo administrador | 45 → 42 | 118,90 | 145,27 | 117,81 |
| Panel técnico | 50 → 50 | 746,94 | 823,74 | 736,88 |
| Mi panel punto de venta | 57 → 55 | 1.063,34 | 1.164,49 | 1.055,62 |

La disminución de consultas entre estas etapas es 14,29 %, 15 %, 6,67 %, 0 % y 3,51 %, respectivamente. La primera etapa ya incluía cambios ANS y los tiempos no fueron obtenidos bajo una carga de máquina controlada.

Tras extender la reutilización ANS al resumen de técnicos y atención, otra serie del panel administrador con 5.000 tickets y 100 muestras registró 66 consultas, media 1.571,23 ms, p95 1.790,26 ms y CPU 1.557,19 ms/petición. Son 30 consultas menos que las 96 de la etapa inmediatamente anterior (31,25 %); la primera serie de este tamaño tuvo 112. Los tiempos se registraron en momentos distintos y no prueban por sí solos causalidad.

Con 10.000 tickets sintéticos, 100 muestras sin instrumentación de memoria, en el proceso iniciado antes de agrupar contadores y compartir la instantánea entre métricas y series:

| Vista y rol | SQL | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 172 | 4.812,08 | 5.590,95 | 4.762,97 |
| Accesos administrador | 40 | 113,93 | 165,69 | 111,88 |
| Monitoreo administrador | 45 | 231,54 | 287,62 | 229,38 |
| Panel técnico | 60 | 2.014,55 | 2.406,83 | 1.989,84 |
| Mi panel punto de venta | 77 | 2.521,39 | 2.879,42 | 2.499,22 |

Una repetición de 100 muestras con 10.000 tickets, después de agregar los contadores mensuales y compartir la instantánea ANS, pero antes de la última reutilización del contador de notificaciones, registró:

| Vista y rol | SQL etapa anterior → repetición | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 172 → 146 | 4.812,08 → 3.990,98 | 5.590,95 → 4.465,48 | 4.762,97 → 3.955,47 |
| Mi panel punto de venta | 77 → 76 | 2.521,39 → 2.296,54 | 2.879,42 → 2.581,06 | 2.499,22 → 2.272,66 |

En el panel administrador se observaron 15,12 % menos consultas; la media observada bajó 17,06 % y el p95 20,13 %. No puede atribuirse todo ese cambio de tiempo a las modificaciones: se ejecutaron otras tareas locales durante las pruebas y la carga no estaba controlada. No hay línea base anterior a todas las optimizaciones con 10.000 tickets ni medición equivalente posterior al último cambio de notificaciones.

Tras ampliar la reutilización ANS al resumen de técnicos y atención, y antes de la posterior eliminación de cálculos idénticos para evidencia verificada, una nueva serie del panel administrador con 10.000 tickets y 100 muestras registró 86 consultas, media 2.934,35 ms, p95 3.125,57 ms y CPU 2.918,28 ms/petición. Frente a las 146 consultas de la etapa anterior son 60 menos (41,10 %); frente a las 172 de la primera serie de este tamaño son 86 menos (50 %). La comparación temporal no controla la carga de la estación.

El microajuste experimental descartado se midió también con 10.000 tickets y 100 muestras: 86 consultas, media 3.209,84 ms, p95 4.239,29 ms y CPU 3.150,78 ms/petición. Estas cifras fueron peores en la ejecución observada y no se consideran una mejora. Se restituyó el cálculo anterior, correspondiente a la serie de 2.934,35 ms descrita arriba.

Posteriormente, Mi panel se repitió con 10.000 tickets y 100 muestras tras compartir el contador de notificaciones: 75 consultas, media 2.328,33 ms, p95 2.571,27 ms y CPU 2.308,44 ms/petición. Frente a las 77 consultas de la primera ejecución de ese tamaño son 2 menos (2,60 %); las diferencias de tiempo no permiten establecer causalidad por la carga local variable.

Tras los últimos cambios, Accesos y Monitoreo se repitieron también con 10.000 tickets y 100 muestras: Accesos 34 consultas (antes 40), media 91,64 ms, p95 113,32 ms y CPU 90,31 ms/petición; Monitoreo 42 consultas (antes 45), media 186,21 ms, p95 210,51 ms y CPU 185,78 ms/petición. Las reducciones observadas de consultas son 15 % y 6,67 %, respectivamente; no se atribuyen causalmente las variaciones de tiempo.

Tras compartir también la instantánea ANS entre métricas y series, otra comprobación de dos peticiones con 100 tickets registró 51 consultas en el panel administrador: 13 menos que las 64 iniciales (20,31 %). Solo se afirma esa reducción de consultas; la muestra de dos peticiones no permite evaluar latencia.

Se repitió el conjunto con 100 peticiones por vista y 100 tickets después de los cambios del panel administrador y antes del último cambio del panel de punto de venta:

| Vista y rol | SQL | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 51 | 143,99 | 201,24 | 143,44 |
| Accesos administrador | 40 | 56,82 | 79,69 | 56,41 |
| Monitoreo administrador | 45 | 57,05 | 78,99 | 56,88 |
| Panel técnico | 42 | 97,50 | 139,25 | 96,25 |
| Mi panel punto de venta | 39 | 120,22 | 179,53 | 118,28 |

Esta repetición confirma el número de consultas, no una reducción de latencia respecto de la línea base: las demás vistas también variaron y la estación no estuvo controlada.

Después del último cambio de Mi panel, una repetición separada con 100 tickets y 100 muestras por vista arrojó:

| Vista y rol | SQL inicial → final | Media inicial → final (ms) | p95 inicial → final (ms) | CPU inicial → final (ms) |
|---|---:|---:|---:|---:|
| Panel administrador | 64 → 51 | 126,55 → 143,48 | 158,66 → 218,26 | 124,69 → 142,66 |
| Mi panel punto de venta | 39 → 38 | 84,26 → 98,41 | 101,90 → 127,22 | 83,91 → 97,50 |

La reducción de consultas para Mi panel es 2,56 % en esta muestra. Los tiempos no prueban una mejora: las mediciones inicial y final no se hicieron en un entorno de carga controlada y la final fue mayor.

Con la reutilización posterior del contador de notificaciones, otra ejecución de Mi panel con 100 tickets y 100 muestras registró 37 consultas, media 100,47 ms, p95 131,90 ms y CPU 99,53 ms/petición. Frente a las 39 iniciales son 2 consultas menos (5,13 %). La prueba coincidió parcialmente con otra carga local y no acredita una mejora de latencia.

Última ejecución de 100 muestras con 100 tickets, sin instrumentación de memoria, después de los cambios descritos:

| Vista y rol | SQL | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 51 | 142,55 | 190,10 | 142,19 |
| Accesos administrador | 40 | 68,05 | 124,17 | 66,41 |
| Monitoreo administrador | 45 | 58,77 | 86,85 | 58,28 |
| Panel técnico | 42 | 90,28 | 124,38 | 88,59 |
| Mi panel punto de venta | 37 | 110,24 | 163,83 | 108,91 |

La red está deshabilitada en estas mediciones: Accesos no incluye sincronización GLPI real. Comparadas con los 64/40/45/46/39 iniciales, las consultas descienden 20,31 % en administrador, 8,70 % en técnico y 5,13 % en Mi panel; no cambian en Accesos ni Monitoreo para esta ruta sin GLPI.

Después de esa tabla, la agregación de los indicadores de Accesos se verificó con dos muestras y 100 tickets: 34 consultas en vez de 40 (15 % menos). La equivalencia de los siete conteos se comprobó en SQLite y mediante consultas de lectura en SQL Server; a continuación se muestra la repetición de 100 muestras.

La repetición posterior a los cambios de Accesos y Monitoreo usó 100 muestras por vista, 100 tickets, SQLite temporal y sin instrumentación de memoria:

| Vista | Consultas iniciales → posteriores | Media inicial → posterior (ms) | p95 inicial → posterior (ms) | CPU posterior (ms/petición) |
|---|---:|---:|---:|---:|
| Panel administrador | 64 → 51 | 126,55 → 147,19 | 158,66 → 203,93 | 143,28 |
| Accesos administrador | 40 → 34 | 44,78 → 56,37 | 58,65 → 76,37 | 55,31 |
| Monitoreo administrador | 45 → 42 | 51,07 → 51,40 | 75,32 → 74,50 | 50,47 |
| Panel técnico | 46 → 42 | 78,66 → 73,96 | 115,23 → 99,51 | 73,12 |
| Mi panel punto de venta | 39 → 37 | 84,26 → 87,95 | 101,90 → 106,77 | 87,66 |

Las reducciones de consultas son respectivamente 20,31 %, 15 %, 6,67 %, 8,70 % y 5,13 % para este escenario. Los cambios de tiempos son observaciones de una estación compartida; no demuestran una mejora causal ni representan producción. La carga real de GLPI está excluida.

Una última repetición del panel administrador, tras compartir también la evaluación ANS con los técnicos y la lista de atención, registró con 100 tickets y 100 muestras: 48 consultas, media 125,32 ms, p95 169,43 ms y CPU 124,22 ms/petición. Son 16 consultas menos que las 64 iniciales (25 %), para este escenario; la variación de tiempo no demuestra causalidad.

Otra serie de 100 muestras por vista con 100 tickets, sin instrumentación de memoria, cubrió estas rutas adicionales. La ruta `mis_tickets` devolvió una redirección 302 y no se midió como respuesta de vista. Son resultados posteriores, no comparaciones antes/después.

| Rol y ruta | Consultas | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Administrador: tickets | 32 | 52,77 | 61,54 | 52,34 |
| Administrador: reportes | 32 | 52,06 | 59,13 | 51,72 |
| Administrador: categorías | 33 | 31,10 | 38,11 | 30,62 |
| Administrador: papelera | 24 | 30,50 | 35,16 | 30,16 |
| Administrador: programador | 30 | 39,75 | 45,93 | 39,38 |
| Técnico: monitoreo | 35 | 54,93 | 62,48 | 54,22 |
| Técnico: programador | 30 | 47,27 | 83,36 | 47,19 |
| Punto de venta: papelera | 18 | 25,31 | 36,36 | 25,00 |
| Punto de venta: categorías | 19 | 22,25 | 26,36 | 21,88 |

Tras corregir el contador de menú, se repitieron las rutas del observador con otras 100 muestras por vista:

| Ruta del observador | Consultas | Media (ms) | p95 (ms) | CPU (ms/petición) |
|---|---:|---:|---:|---:|
| Panel | 36 | 59,41 | 71,70 | 58,91 |
| Usuarios | 19 | 96,07 | 112,07 | 95,31 |
| Mi lista | 23 | 35,72 | 43,97 | 35,62 |
| Monitoreo | 29 | 59,15 | 89,86 | 58,75 |
| Zonas | 16 | 30,10 | 36,91 | 30,00 |

Las listas anteriores no cubren todas las rutas parametrizadas, AJAX ni modales. La consulta añadida para el observador es necesaria para mostrar el contador que antes quedaba en cero por el error.

En una ejecución separada, con `tracemalloc`, tras la primera optimización (no el estado final), los picos de asignaciones rastreadas fueron 38.969,4 KiB para el panel administrador y 21.085,7 KiB para el técnico, con 100 muestras cada uno. No son RSS ni consumo total del proceso y no tienen un antes comparable.

Una ejecución separada de 100 muestras por vista con la versión posterior, 100 tickets y `tracemalloc` registró picos rastreados de 33.799,2 KiB para el panel administrador y 33.780,1 KiB para Mi panel; sus medias instrumentadas fueron 541,77 ms y 380,93 ms. Estos picos no son RSS, no son directamente comparables entre vistas por el estado del proceso, y sus tiempos no deben compararse con los de las ejecuciones sin instrumentación.

Tras conservar las optimizaciones finales ANS se repitió la prueba instrumentada con 100 muestras y 100 tickets: panel administrador 34.350,0 KiB de pico rastreado, media 433,16 ms y p95 517,86 ms; Mi panel 34.211,7 KiB, media 338,69 ms y p95 406,65 ms. No son RSS ni una comparación directa con las mediciones sin instrumentación.

Durante la prueba posterior de 5.000 tickets se observó una muestra puntual del conjunto residente del proceso Python de 159.170.560 bytes (aproximadamente 151,8 MiB). No es el máximo ni el consumo aislado de una vista, e incluye el entorno de pruebas y los datos sintéticos.

Durante la prueba de 10.000 tickets se observó una muestra puntual de 183.283.712 bytes (aproximadamente 174,8 MiB) en el proceso Python de la prueba. Tampoco es un máximo ni equivale a memoria de Passenger.

Una única navegación anónima local en navegador, durante otra prueba sintética, registró 21 recursos, 1.392.510 bytes transferidos, TTFB 230,3 ms, DOMContentLoaded 1.084,5 ms y carga 1.235,8 ms. Es solo diagnóstico, no una medición comparativa ni de vistas autenticadas. Los recursos más grandes observados fueron `dogger-theme.css` (526.103 bytes), el logotipo PNG (431.043 bytes), `dark-surfaces.css` (119.404 bytes) y `dogger.js` (114.282 bytes); los tamaños reflejan esa transferencia concreta, no necesariamente producción con WhiteNoise.

## Cambios verificados

- Los cuatro gráficos de vencimientos del tablero reutilizan la evaluación ANS ya realizada para el mismo conjunto de tickets. No hay caché entre peticiones ni cambios en permisos.
- Las métricas y series del panel administrador leen una vez la evidencia ANS y calculan separadamente los resultados estricto y provisional sobre la misma instantánea de datos.
- Los cuatro contadores de cada mes se agregan en una sola consulta por período, en lugar de cuatro. La prueba compara resultados y filtros con los conteos anteriores, también para conjuntos vacíos.
- Métricas y series de una misma petición comparten la instantánea ANS construida sobre sus mismos objetos; no se comparte con otros usuarios, procesos o peticiones.
- El resumen de técnicos y la lista de atención también reutilizan esa instantánea cuando usan los mismos tickets. Un perfil con `cProfile` y 1.000 tickets observó 28 evaluaciones de lote en cuatro peticiones antes de este último cambio; el perfil añade sobrecarga y no se usa como latencia normal.
- Se evaluó evitar un cálculo para evidencia ANS verificada, pero se descartó porque las mediciones no demostraron una mejora de latencia ni CPU. El resultado estricto y el provisional siguen calculándose por separado.
- El total de tickets de Mi panel se incorpora a la agregación de sus otros indicadores, sin aplicar los filtros visuales ni incluir tickets de otras personas.
- En la búsqueda de técnicos, la lista de perfiles GLPI obtenida con éxito se reutiliza dentro de la misma petición. La prueba simulada midió dos llamadas a `list_users` antes y una después; si la primera falla o llega vacía se conserva la segunda oportunidad. Esto no elimina la sincronización automática bloqueante de Accesos ni mide el servicio externo real.
- El total de notificaciones sin revisar se reutiliza entre la vista y el menú únicamente en la misma petición, con clave de usuario y rol. No se comparte entre procesos ni solicitudes.
- Siete conteos globales de cuentas en Accesos se reúnen en una sola agregación, manteniendo sus filtros de rol, GLPI y actividad.
- Monitoreo reutiliza los elementos y relaciones del supervisor seleccionado durante la petición, sin compartirlos entre usuarios o solicitudes.
- En la pestaña «Mis solicitudes» del panel técnico se eliminó una paginación adicional cuyo resultado se sobrescribía. Para búsquedas o páginas sin límite se conserva la carga del queryset porque su caché evita consultas adicionales del paginador. No se dispone de una medición anterior específica para esa pestaña, por lo que no se cuantifica su mejora.
- Se corrigió un fallo anterior del contador de lista del observador: faltaba importar el modelo y una excepción silenciosa devolvía cero. La prueba reproduce dos observadores y verifica que cada uno cuenta solo su lista.
- MSAL recibe `timeout=10` para sus solicitudes HTTP; cada solicitud tiene ese límite, no todo el proceso. La petición de envío de Graph ya tenía un límite de 20 segundos. No se efectuaron envíos reales ni se midió latencia de Graph.
- [Diagnóstico para cPanel](../scripts/diagnostico_cpanel_rendimiento.py): solo lectura de configuración general; no ejecuta carga ni imprime credenciales. Debe ejecutarse con el entorno virtual y la configuración del proyecto, desde el archivo situado en `scripts/`. Los metadatos de índices y conteos de la cola requieren activar `DOGGER_DIAGNOSTICO_INDICES=1`: en SQL Server la consulta detallada no terminó oportunamente y se interrumpió, de modo que debe ejecutarse solo en una ventana apropiada. El diagnóstico básico sí terminó en SQLite y SQL Server; la modalidad detallada no se validó en MySQL/MariaDB.

## Pruebas

- 50 pruebas de historial ANS y gráficos: correctas, incluida la equivalencia del cálculo doble y la verificación de que la agrupación reutilizada no realiza consultas.
- Tras los cambios adicionales, 78 pruebas de historial ANS, gráficos, agregación mensual, cambio de rol y Graph terminaron correctamente en SQLite.
- 5 pruebas simuladas del backend Graph: correctas; verifican, entre otros aspectos, el timeout configurado, el fallo de obtención del token sin envío y que no se repita automáticamente un envío incierto.
- La prueba de agregación mensual pasa en SQLite y verifica una consulta por período.
- 34 pruebas de papelera de usuario y zonas pasaron en SQLite, incluida la nueva comprobación de filtros y aislamiento del contador. En SQL Server se comprobó por lectura puntual la equivalencia del total agregado.
- 5 pruebas de Accesos/GLPI simulado pasaron, incluida la reutilización de perfiles, los reintentos tras respuesta vacía o error y la equivalencia de indicadores agrupados.
- 23 pruebas de contadores pasaron, incluida la separación entre peticiones, usuarios y roles.
- 64 pruebas existentes de Monitoreo y una prueba adicional de carga única del supervisor pasaron en SQLite.
- 7 pruebas de solicitudes del panel y ANS pasaron tras eliminar la carga descartada.
- Tras conservar la caché del queryset en búsquedas y «mostrar todo», pasaron 21 pruebas de solicitudes/ANS y una prueba específica de coincidencia entre tarjetas y tabla.
- 54 pruebas de historial ANS, paneles y roles técnicos pasaron tras ampliar la reutilización de la instantánea.
- El experimento descartado pasó las pruebas de historial ANS; adicionalmente se conservó una prueba de equivalencia para un ticket resuelto con historial.
- Tras descartar el experimento, 77 pruebas de ANS, paneles, roles técnicos y autoasignación transaccional pasaron en SQLite.
- Se reprodujo primero el contador incorrecto del observador y luego pasaron las 6 pruebas de contadores, incluida la separación entre dos observadores.
- Carga exploratoria aislada con [la prueba optativa](../apps/tickets/test_carga_aislada.py): cuatro roles, cinco peticiones por rol, 100 tickets, cuatro trabajadores y red externa bloqueada; 20/20 respuestas HTTP 200 en 1,96 s (10,22 solicitudes/s). Medias por rol: administrador 389,72 ms, técnico 300,73 ms, observador 263,14 ms y punto de venta 360,82 ms. Son solo cinco muestras por rol, con cliente Django y SQLite temporal en memoria: no permiten inferir capacidad de producción, comportamiento de Passenger ni concurrencia de escritura de SQL Server/MySQL.
- Una repetición sobre el código conservado también obtuvo 20/20 respuestas 200: 3,32 s, 6,02 solicitudes/s; medias administrador 661,43 ms, técnico 549,51 ms, observador 533,85 ms y punto de venta 638,77 ms. La variación entre ejecuciones refuerza que es una comprobación exploratoria, no una prueba de capacidad.
- En la conexión SQL Server configurada se verificó en modo solo lectura que la agregación coincide con los cuatro conteos anteriores para un filtro vacío y otro correspondiente a un ticket existente. No se crearon bases ni datos; esto no reemplaza pruebas completas, concurrencia ni validación de todos los estados.
- Una ejecución adicional de 57 pruebas tuvo una falla en `AnsReferenciaSinBaseTest.test_reapertura_limpia_fechas_de_resolucion_y_cierre`: el caso prohíbe acceso a la base de datos y el guardado actual abre una transacción. Es independiente de las rutas modificadas; no se alteró la prueba para ocultarla.
- Diagnóstico cPanel ejecutado localmente en SQLite: correcto. No sustituye su ejecución en el servidor.

## Archivos de esta fase

- [Vistas y agregaciones](../apps/tickets/views.py), [Monitoreo](../apps/tickets/views_monitoreo.py), [procesadores de contexto](../apps/tickets/context_processors.py) y [motor ANS](../apps/tickets/services/motor_ans.py).
- [Backend Graph](../config/graph_email_backend.py) y [pruebas simuladas](../apps/notificaciones/test_graph_simulado.py).
- [Medición de vistas](../apps/tickets/test_benchmark_vistas.py), [carga aislada](../apps/tickets/test_carga_aislada.py), [indicadores de Accesos/GLPI](../apps/tickets/test_rendimiento_glpi_ajax.py), [agregación mensual](../apps/tickets/test_rendimiento_dashboard_mes.py), [contadores globales](../apps/tickets/test_rendimiento_contadores.py), [historial ANS](../apps/tickets/test_motor_ans_historial.py), [Monitoreo](../apps/tickets/test_monitoreo_zonas.py), [solicitudes del técnico](../apps/tickets/test_panel_mis_solicitudes.py) y [papelera y Mi panel](../apps/tickets/test_papelera_usuario.py).
- [Diagnóstico cPanel](../scripts/diagnostico_cpanel_rendimiento.py) y este informe. El árbol ya contenía otros cambios ajenos a esta fase, que no se revirtieron.

## Pendiente y riesgos

- La apertura normal de Accesos todavía sincroniza GLPI de forma síncrona si está habilitado. La sincronización cambia cuentas y sus estados; desplazarla a una cola exige serialización entre procesos, recuperación y despliegue confirmado del cron. No se cambió silenciosamente a una tarea que pudiera quedar sin ejecutar o competir con otra.
- La generación automática de códigos recorre el historial completo de códigos y realiza un conteo; puede escalar mal al crear tickets. Los datos sintéticos de estas mediciones usan códigos explícitos y no miden esa ruta. Sustituirla requiere preservar los formatos, códigos históricos, unicidad y concurrencia en ambos motores; sigue pendiente una solución validada.
- La cola durable existente requiere su procesador programado. Los mensajes con resultado externo incierto requieren revisión para evitar duplicados; no se han reintentado automáticamente. No se ha probado la concurrencia real entre workers de Passenger.
- Faltan pruebas con el código final en todos los tamaños, roles y rutas parametrizadas, carga concurrente representativa en motores reales, tiempos de navegador autenticado y métricas de conexiones. La captura de memoria instrumentada no cubre todos los tamaños y vistas.
- La conexión SQL Server responde, pero no tiene configurado un nombre de base `TEST` explícito; no se creó ni se borró ninguna base y no se ejecutaron pruebas concurrentes contra los datos habituales. Tampoco se dispone de una instancia aislada MySQL/MariaDB ni del hosting: quedan pendientes regresión completa y planes de ejecución en ambos motores, compatibilidad bajo concurrencia, configuración efectiva de WhiteNoise/Passenger/cron y mediciones en un entorno autorizado. La conexión SQL Server configurada solo se utilizó para las consultas puntuales de lectura indicadas arriba.
- El backend de caché local por proceso observado en SQLite no garantiza coherencia entre procesos Passenger. No se sustituyó por infraestructura no disponible.
