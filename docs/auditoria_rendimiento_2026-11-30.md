# Auditoría de rendimiento: avances y límites

Fecha: 30 de noviembre de 2026.

## Alcance medido

Se midió la ejecución del procesador de contexto `dogger_config` con peticiones aisladas de prueba y una base SQLite temporal. Los totales incluyen todas las consultas realizadas por ese procesador en la configuración de prueba, no toda la respuesta HTTP. No representan datos, latencia ni carga de producción.

| Rol | Consultas antes | Consultas después | Conteos de «sin asignar» antes → después |
| --- | ---: | ---: | ---: |
| Administrador | 10 | 9 | 2 → 1 |
| Técnico | 5 | 4 | 2 → 1 |
| Punto de venta | 9 | 8 | 1 → 0 |

En administrador y técnico se reutiliza el resultado solo dentro de la misma petición; los fallos no se guardan. Para punto de venta se evita el conteo porque ese valor no interviene en sus indicadores. Las peticiones posteriores vuelven a consultar la base de datos. No se introdujo caché compartida ni una migración.

## Pruebas

- `SMOKE_TEST_SQLITE=1 ... manage.py test apps.tickets.test_rendimiento_contadores apps.tickets.test_contadores_revision --verbosity 1`: 22 pruebas aprobadas tras los cambios.
- Un conjunto previo de siete módulos ejecutó 157 pruebas: 154 aprobadas y tres fallidas de `apps.accounts.test_cambio_rol`. Las tres pruebas fallidas comprueban la ubicación o el texto anteriores del control de cambio de rol; la interfaz del perfil ya había sido modificada antes de esta auditoría. No se afirma que sean fallos causados por la optimización de consultas. La suite completa no se ejecutó.
- La repetición de `apps.accounts.test_cambio_rol` ejecutó 21 pruebas y confirmó esas mismas tres fallas: `test_el_boton_va_junto_al_nombre_del_usuario`, `test_insignias_muestran_rol_base_y_vista_activa_y_permiten_regresar` y `test_sin_la_casilla_no_sale_el_boton`.

## Revisión técnica inicial

- WhiteNoise ya está configurado en producción con almacenamiento comprimido y manifiesto; en modo DEBUG se desactiva su middleware.
- La caché configurada es `LocMemCache`: es independiente por proceso, por lo que no proporciona invalidación compartida entre procesos Passenger. No se ha cambiado ni se ha cacheado información sensible entre usuarios.
- El buscador global ya usa debounce de 300 ms y cancelación con `AbortController`; las tablas AJAX incluyen debounce y cancelación.
- El cliente GLPI usa un timeout configurable, con valor predeterminado de 30 segundos. No se modificó sin medir disponibilidad, reintentos y comportamiento real del servicio.
- El proyecto incluye una cola durable configurable para producción y operaciones de autoasignación con transacciones y bloqueos. No se modificaron sus garantías de concurrencia.
- La entrada Passenger disponible importa la aplicación WSGI del proyecto; no se ha verificado la configuración del servidor cPanel.

## Trabajo pendiente y limitaciones

Esta es una auditoría parcial, no una certificación integral. Faltan perfiles de CPU y memoria, tiempos de carga, promedios y p95 antes/después con datos y concurrencia representativos, y un inventario de consultas y planes SQL de todas las vistas. Tampoco se midieron Microsoft Graph, GLPI, red, Passenger ni WhiteNoise en el entorno real; no se ejecutaron pruebas en SQL Server ni MySQL/MariaDB, ni de todos los roles y vistas en ambos temas.

Antes de aplicar índices, cambios de caché o modificaciones de timeout se deben medir los motores reales y verificar planes de consulta, permisos, invalidación, reintentos y transacciones. Las tres pruebas de cambio de rol deben revisarse contra los requisitos actuales de interfaz y ejecutarse de nuevo. No hay evidencia para cuantificar una mejora de latencia, CPU, memoria o carga de página.
