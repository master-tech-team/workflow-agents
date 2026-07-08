---
name: import-context
description: "Importa un directorio de fixes de una versión pasada marcándolos como Implementados."
---

# Importar Contexto de Fixes

Este comando escanea un directorio de origen con fixes antiguos, los copia a las carpetas del proyecto activo y los registra bajo la sección '## Implementados' en el índice `00-indice.md` para evitar repetir soluciones de versiones previas.

## Ejecución

Cuando el usuario escribe `/import-context <ruta_directorio>`, debes ejecutar:
```bash
./tools/fixes-agent/import-context "<ruta_directorio>"
```
y resumir la cantidad de fixes importados con éxito.
