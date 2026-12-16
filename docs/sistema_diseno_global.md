# Sistema de diseño global de Dogger HelpDesk

## Archivo principal

`static/css/sistema-diseno-global.css` contiene los tokens visuales compartidos:
tipografía, pesos, espaciados, controles, radios, iconos y medidas responsive.

## Uso

- Inter debe cargarse desde `static/fonts/`; no hay dependencia de CDN.
- Las clases visuales existentes pueden seguir usándose.
- Para nueva interfaz, reutilizar los tokens `--text-*`, `--space-*`,
  `--control-height`, `--radius-*` y `--icon-*`.
- Las tarjetas KPI reutilizan los contenedores `.dash-stat`, `.corp-kpi`,
  `.ticket-kpi` y `.pv-kpi`.
- Las tablas deben mantener encabezado compacto y contenido legible.
- Los controles deben usar tamaños normales o compactos sin alterar IDs,
  rutas, JavaScript o atributos existentes.

## Compatibilidad

El modo claro y oscuro se conserva. Las reglas globales no alteran modelos,
migraciones, permisos, autenticación, GLPI, ANS ni autoasignación.
