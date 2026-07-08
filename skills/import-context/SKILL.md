---
name: import-context
description: "Importa un directorio de fixes de una versión pasada convirtiéndolos al nuevo formato."
---

# Importar Contexto de Fixes

Este comando escanea un directorio con fixes antiguos, los migra al nuevo formato hash-fecha-slug, los clasifica en las carpetas de estado (`pending/`, `implemented/` o `archived/`), los indexa en `00-index.yaml` y genera un reporte detallado en `import-report-*.yaml`.

## Ejecución

Cuando el usuario escribe `/import-context <ruta_directorio>`, debes ejecutar:
```bash
./tools/fixes-agent/import-context "<ruta_directorio>"
```
y resumir los fixes importados y reportados con éxito.
