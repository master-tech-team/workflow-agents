---
description: Escanea un directorio legacy de fixes, los migra al nuevo formato hash-fecha-slug, los copia a la estructura de resultados, actualiza el índice y realiza la limpieza
argument-hint: "<ruta al directorio de fixes anteriores>"
---

# /import-context

Ruta recibida:

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/import-context-prompt.yaml](file:///.ia/shared/fixes/import-context-prompt.yaml)

Asegúrate de pasar los argumentos recibidos como inputs al prompt:
- `source_path`: "$ARGUMENTS"
