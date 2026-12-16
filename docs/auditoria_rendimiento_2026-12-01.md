# Auditoría de rendimiento — segunda fase

## Alcance y metodología

Se midieron vistas seleccionadas con Django Test Client, SQLite temporal, cuatro cuentas sintéticas, 20 tickets, red HTTP deshabilitada y 10 muestras por vista después de una carga de calentamiento. No se midieron navegador, red, WSGI/Passenger, servicios reales ni datos de producción. `manage.py test` desactiva algunas cachés de la aplicación; el resultado no representa una instalación productiva. El instrumento es `apps/tickets/test_benchmark_vistas.py` y se activa con `SMOKE_TEST_SQLITE=1`, `DOGGER_BENCHMARK_LOCAL=1` y `DOGGER_BENCHMARK_MUESTRAS=10`.

Los tiempos incluyen la instrumentación `tracemalloc`; CPU es tiempo de proceso promedio por petición, no porcentaje de utilización. La memoria es el pico de asignaciones rastreadas por Python durante diez solicitudes, no RSS ni memoria total del servidor. Con solo diez muestras, p95 por rango más cercano equivale al máximo observado: es exploratorio, no un percentil estable. Las mediciones de consultas son de una petición separada. Los patrones SQL similares identificados se normalizan para diagnóstico y no prueban por sí solos un N+1 o consulta idéntica. Las series anterior y posterior no son una prueba controlada de velocidad: cargas de la máquina, caché y planificación pueden variar.

## Vistas medidas

Tiempo anterior y posterior en milisegundos (media/p95); consultas por petición antes → después. CPU posterior en ms/petición y pico Python en KiB durante la serie. Los valores de memoria no deben sumarse como memoria persistente.

| Rol | Vista | Antes media/p95 | Después media/p95 | SQL antes→después | CPU después | Pico Python |
|---|---|---:|---:|---:|---:|---:|
| Admin | Panel | 340,61 / 408,77 | 350,18 / 388,58 | 64 → 64 | 350,00 | 6765,2 |
| Admin | Tickets | 193,43 / 255,26 | 213,59 / 294,93 | 32 → 32 | 210,94 | 3247,2 |
| Admin | Accesos | 144,73 / 162,08 | 157,35 / 198,51 | 40 → 40 | 157,81 | 4303,4 |
| Admin | Reportes | 141,39 / 164,31 | 151,91 / 187,85 | 32 → 32 | 148,44 | 3774,0 |
| Admin | Categorías | 110,86 / 124,06 | 112,08 / 128,88 | 33 → 33 | 110,94 | 2097,7 |
| Admin | Monitoreo | 216,02 / 395,68 | 155,57 / 184,12 | 45 → 45 | 154,69 | 2784,5 |
| Admin | Papelera | 103,46 / 118,40 | 106,12 / 145,45 | 24 → 24 | 104,69 | 1472,7 |
| Admin | Programador | 125,71 / 160,11 | 125,61 / 151,24 | 30 → 30 | 125,00 | 2391,7 |
| Técnico | Panel | 245,04 / 266,98 | 255,12 / 309,73 | 47 → 46 | 254,69 | 4063,4 |
| Técnico | Monitoreo | 184,24 / 253,75 | 162,11 / 194,75 | 36 → 35 | 159,38 | 1943,5 |
| Técnico | Programador | 152,12 / 239,94 | 123,13 / 156,20 | 31 → 30 | 121,88 | 2352,1 |
| Observador | Panel | 207,95 / 245,50 | 215,99 / 245,63 | 35 → 35 | 214,06 | 1415,0 |
| Observador | Usuarios | 175,69 / 219,58 | 175,03 / 198,89 | 18 → 18 | 175,00 | 1651,7 |
| Observador | Mi lista | 102,69 / 136,80 | 110,17 / 125,75 | 22 → 22 | 110,94 | 1278,2 |
| Observador | Monitoreo | 195,27 / 208,96 | 199,00 / 233,61 | 28 → 28 | 200,00 | 4168,0 |
| Observador | Zonas | 82,26 / 112,99 | 84,05 / 117,11 | 15 → 15 | 81,25 | 1937,8 |
| Punto de venta | Mi panel | 241,20 / 290,13 | 243,65 / 266,29 | 39 → 39 | 242,19 | 5218,9 |
| Punto de venta | Mi papelera | 83,87 / 99,08 | 87,44 / 114,67 | 18 → 18 | 84,38 | 1978,3 |
| Punto de venta | Categorías | 81,21 / 95,16 | 83,58 / 91,94 | 19 → 19 | 81,25 | 1924,0 |

La ruta `tickets:mis_tickets` devolvió 302 en este montaje y no se registró como vista 200. No se cubrieron todas las rutas, estados, permisos, tamaños de datos ni todas las variantes de filtros. Las diferencias temporales de la tabla no demuestran mejoras ni regresiones. En las tres vistas del técnico se redujo una consulta: 47→46 (2,13 %), 36→35 (2,78 %) y 31→30 (3,23 %).

## Cambios verificados

1. El filtrado AJAX de Accesos ya no inicia la sincronización automática de cuentas GLPI. La apertura normal y la sincronización explícita conservan su comportamiento. Con un GLPI simulado que tarda 120 ms, en cinco solicitudes: antes 176,20 ms de media y 221,88 ms p95 exploratorio, con cinco llamadas; después 33,51 ms y 36,06 ms, sin llamadas. La reducción observada de media fue 80,98 % **en esta simulación**, no en producción. La apertura normal y la sincronización forzada aún pueden esperar a GLPI; esto no resuelve todos los bloqueos del servicio.
2. El resumen de calificaciones del técnico combina los conteos positivo y negativo en una agregación: 4→3 consultas (25 %), con votos 2 positivos/1 negativo verificados. En 20 muestras locales se observaron 1,89→1,73 ms de media y 2,18→1,96 ms p95; por el tamaño, entorno y posible actividad concurrente no se atribuye una mejora temporal estadísticamente fiable. Se verificó su repercusión de una consulta en tres vistas del técnico en la tabla anterior.
3. Las pruebas de cambio de rol se adaptaron a los requisitos de interfaz vigentes: acceso en el perfil, rol activo y regreso al rol base. Se conservaron las pruebas de autorización, cambio de rol y protección del último administrador. No se cambió la autorización para obtener un resultado favorable.

## Pruebas

- Cambio de rol: 21 aprobadas.
- Accesos, indicadores y GLPI simulado: 14 aprobadas.
- Calificación y paneles de técnico: 26 aprobadas.
- Notificaciones, Graph simulado, decisión de autoasignación, concurrencia ANS e historial ANS: 80 ejecutadas, una omitida y sin fallas. La omitida es la prueba de concurrencia ANS, que exige opt-in y un motor transaccional de prueba real; SQLite no verifica esa garantía.
- Benchmark por roles: una prueba de medición aprobada; las rutas redirigidas se informan, no se califican como rápidas.

## Hallazgos y riesgos pendientes

- La sincronización GLPI sigue siendo síncrona en la primera apertura de Accesos y la acción forzada; requiere una solución durable, coordinada entre procesos y validada en el hosting. La cola actual admite únicamente funciones autorizadas; trasladarla a un hilo efímero no garantiza ejecución en Passenger.
- GLPI tiene timeout configurable de 30 s por defecto; Graph usa 20 s para el envío HTTP, pero el flujo de obtención de token y los fallos reales no se midieron. Evitar modificar límites o reintentos sin pruebas de recuperación y duplicados.
- El panel de administrador mostró 64 consultas en el montaje. Hay patrones repetidos de ajustes ANS y notificaciones; algunos pueden ser lotes o filtros diferentes. Es necesario perfilar SQL real y confirmar duplicación, cardinalidad y planes antes de modificarlos. En observador las consultas repetidas de puntos se vieron con caché deshabilitada por el ejecutor de pruebas; no extrapolar a producción.
- El sondeo corporativo ya evita peticiones mientras la pestaña está oculta; la búsqueda global y tablas usan debounce y cancelación. No se midieron rendering, modal, ancho de banda ni navegación real en navegador.
- `LocMemCache` es por proceso y no es una caché coordinada entre procesos Passenger. No se implementó invalidación compartida ni se agregaron servicios. WhiteNoise y Passenger deben validarse con los archivos y configuración reales del hosting.
- Los controladores locales de SQL Server y MySQL están instalados, pero no se conectó a instancias ni se ejecutaron pruebas o planes en esos motores. Faltan RSS y conexiones reales, carga concurrente, índices y consultas lentas por motor, mediciones representativas de p95, pruebas funcionales completas por rol, temas y navegador, y todas las rutas restantes. No se ha completado la auditoría integral ni se garantiza ausencia de N+1 o bloqueos externos.

## Archivos de esta fase

- `apps/tickets/views.py`: consulta agregada y exclusión de sincronización automática durante filtros AJAX.
- `apps/tickets/test_benchmark_vistas.py`, `apps/tickets/test_rendimiento_glpi_ajax.py`, `apps/tickets/test_rendimiento_calificacion.py`: instrumentos y regresión.
- `apps/accounts/test_cambio_rol.py`: contratos de interfaz actualizados conservando validaciones de seguridad.
