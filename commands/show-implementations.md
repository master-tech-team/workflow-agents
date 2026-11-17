---
description: Muestra las implementaciones en curso con su estado y avance en fixes (ej. 5/10), rama, siguiente fix y bloqueos
argument-hint: "[all | nombre-corto]"
---

# /show-implementations

Parámetros recibidos:

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/show-implementations-prompt.yaml](file:///.ia/shared/fixes/show-implementations-prompt.yaml)

Asegúrate de pasar los argumentos recibidos como inputs al prompt:
- `filter`: "$ARGUMENTS" (vacío = `active`)
