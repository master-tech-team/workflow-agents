---
description: Lee la documentación del proyecto y, como equipo completo de ingeniería de desarrollo, genera las tareas ordenadas y estandarizadas del MVP bajo .ia/mvp/tasks/pendientes/ e indexa en 00-indice.md
argument-hint: "[ruta_documentación o nombre_proyecto]"
---

# /planning

Parámetros recibidos:

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/planning-prompt.yaml](file:///.ia/shared/fixes/planning-prompt.yaml)

Asegúrate de pasar los argumentos recibidos como inputs al prompt:
- `docs_path`: "$ARGUMENTS"

Nota: Este comando solo se ejecutará si el proyecto ya está definido en la documentación.
