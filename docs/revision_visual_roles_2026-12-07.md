# Revisión visual por roles

Base: commit `436b618`. Validación con servidor local y base SQLite temporal, usuarios y ticket ficticios. No se accedió a producción.

Se recorrieron 25 rutas con anchos de 1920, 1440, 1366, 1024, 768 y 390 px, en temas claro y oscuro. Se verificaron código HTTP, desbordamiento horizontal del documento, referencias SVG locales y estilos del título superior. Todas las rutas devolvieron 200. No se detectó desbordamiento horizontal del documento en esas comprobaciones; esto no verifica que todos los textos interiores estén completos.

- Administrador: panel, tickets, detalle, nueva solicitud, reportes, accesos, categorías, monitoreo, papelera y ajustes.
- Técnico: panel, tickets, detalle, monitoreo, historial, papelera y ajustes.
- Observador: monitoreo, Mi lista y ajustes.
- Punto de venta: Mi panel, detalle, papelera, nueva solicitud y ajustes.

Se corrigieron el título superior de 20 px/700 a 22 px/500, una referencia SVG `i-copy` ausente y el contraste de cifras KPI en modo oscuro. La captura de estilo con `getComputedStyle` confirmó el título 22 px/500 y el texto de KPI oscuro `#F1F5F9` en el panel administrativo. Las mediciones iniciales de tamaños de viewport se hicieron en ventanas de navegador independientes; el ancho de contenido puede diferir del viewport por la barra de desplazamiento.

## Pendiente

La revisión no cubre aún todos los modales, menús, estados, rutas, componentes ni la comprobación sistemática de alineación, textos recortados, contraste y errores JavaScript. Tampoco hay capturas comparativas fiables antes/después: las capturas iniciales estaban recortadas y se descartaron. No se considera cerrada la normalización global.

La regresión general comunicó salida 0; el registro indica 1.044 pruebas, 0 fallos y 20 omitidas. La duración registrada por el ejecutor (1.303,54 s) es inferior a la indicada dentro del log (1.309,202 s); esta discrepancia impide asociar con certeza ambos archivos a una única ejecución y requiere revisión de posibles escrituras concurrentes. Se conservaron las salidas en `regresion_modulos_sqlite/suite_final.log` y `suite_final.json`.
