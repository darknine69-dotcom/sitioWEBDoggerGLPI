# Validación visual de componentes — 9 de diciembre de 2026

## Cambios comprobados

- Monitoreo técnico: indicadores neutros, contenedores de 44 px, iconos de 24 px, cifras de 32 px, tablas de 13 px y títulos de sección de 18 px. Se corrigieron el contraste oscuro y el solapamiento entre un título largo y su descripción en móvil.
- Se eliminó el borde decorativo del pseudoelemento de las tarjetas KPI mediante el sistema global existente.
- Se corrigió la apertura de la confirmación compartida y se comprobó en navegador que recibe el foco y se cierra con Escape.
- Las ventanas y sus botones de cierre recibieron ajustes de marcado accesible; Programador conserva su flujo de confirmación propio.
- Programador: se corrigió la superposición de su confirmación y un ciclo del observador al cerrar un modal. En Chromium, un evento ficticio sin guardar conservó su contenido al elegir «Continuar editando» y se cerró al elegir «Descartar cambios», sin guardar el evento.

## Evidencia

- [Capturas aisladas del monitoreo técnico](capturas_componentes/monitoreo_tecnico_aislado_v3_20261209/resultados.json): 12 combinaciones, seis anchos y dos temas, fuente cargada y ancho de imagen coincidente. El título y la descripción de puntos de venta no se solapan en las 12 mediciones. Estas capturas son anteriores a la última eliminación global del borde decorativo.
- [Capturas comparativas previas de menús por rol](capturas_componentes/componentes_4576ce1f43/resultados.json) y [modal de usuario](capturas_componentes/modal_8dcb06f648/resultados.json). No constituyen una comparación completa de todos los componentes.
- [Confirmación del Programador](capturas_componentes/programador_aislado_v2_20261209/resultados.json): 12 combinaciones, imágenes del tamaño esperado, confirmación dentro del viewport, conservación del texto al continuar y cierre al descartar. No se registraron excepciones JavaScript en estos recorridos.
- Las capturas del navegador integrado en `monitoreo_tecnico_20261207` y `monitoreo_tecnico_20261209` son inválidas: su ancho no corresponde al viewport. Se conservaron sin sobrescribir.
- [Regresión general aislada](regresiones_aisladas/20261207T175510Z-59a18a10/resultado.json): 1055 pruebas, cero fallos o errores, 20 omisiones, código 0; 5682,85 s medidos por el ejecutor y 5676,446 s por Django. Se ejecutó sobre `c469098` y el diff indicado en el resultado; las dos correcciones CSS posteriores de contraste y separación, y la eliminación posterior del borde decorativo, no están incluidas en esa ejecución.
- La ejecución `20261209T125737Z-3b25bfd9` empezó sobre `3843b76`, pero el árbol de trabajo cambió durante su ejecución para corregir el cierre de modales. Su resultado no debe atribuirse a un único commit sin repetirla sobre una copia aislada e inmutable.
- La ejecución `20261209T131601Z-997a7a7a` se interrumpió por una clave de sesiones ausente en el entorno de prueba. La ejecución `20261209T131820Z-2b5eb515` usa una clave ficticia y el código archivado de `313ee10`; se debe consultar su resultado antes de atribuirle una aprobación. El ajuste tipográfico posterior de la confirmación no forma parte de ese commit.
- [Regresión específica](validacion_visual_monitoreo_final.log): 28 pruebas aprobadas, código 0, 45,5 s de reloj. Es posterior a las correcciones locales de contraste y separación, pero anterior a la eliminación del borde global.
- `manage.py check` y `makemigrations --check --dry-run`: correctos después de la última modificación CSS. `node --check` pasó para los dos scripts modificados.

## Límites pendientes

La evidencia anterior no demuestra que todos los modales, filtros, tooltips y estados de las 25 rutas hayan sido interactuados en las 12 combinaciones de resolución y tema. Tampoco existe una captura antes/después emparejada del monitoreo técnico con los mismos datos. La revisión visual integral y una regresión general sobre el diff definitivo permanecen pendientes; no deben presentarse como aprobadas.
