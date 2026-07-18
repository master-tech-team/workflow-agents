---
description: Identifica un proyecto/módulo del espacio de trabajo por su nombre, escanea su código fuente y genera/extrae los casos de uso principales y de borde para que los testers los validen.
argument-hint: "<nombre_del_proyecto>"
---

# /test-cases

Proyecto especificado:

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/test-cases-prompt.yaml](file:///.ia/shared/fixes/test-cases-prompt.yaml)

Asegúrate de pasar los argumentos recibidos como inputs al prompt:
- `project_name`: "$ARGUMENTS"
