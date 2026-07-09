---
description: Analiza un bug/refactor, identifica el scope/proyecto, crea el borrador del fix (formato original YAML) bajo .ia/results/fixes/<proyecto>/pending/ e indexa en 00-indice.md
argument-hint: "<descripción del problema>"
---

# /generate-fix

Descripción recibida:

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/generate-fix-prompt.yaml](file:///.ia/shared/fixes/generate-fix-prompt.yaml)

Asegúrate de pasar los argumentos recibidos como inputs al prompt:
- `issue_description`: "$ARGUMENTS"
