---
description: Detecta automáticamente la siguiente tarea pendiente del MVP en orden de ejecución (o la tarea especificada), codifica la solución, crea pruebas unitarias, ejecuta validaciones y solicita la revisión y confirmación del desarrollador antes de marcarla como aplicada.
argument-hint: "[ID_o_número_de_tarea]"
---

# /apply-planning-task

Tarea especificada (opcional):

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/apply-planning-task-prompt.yaml](file:///.ia/shared/fixes/apply-planning-task-prompt.yaml)

Asegúrate de pasar los argumentos recibidos como inputs al prompt:
- `task_key`: "$ARGUMENTS"

Si no se especifica ningún argumento, el agente detectará y seleccionará automáticamente la siguiente tarea en orden estricto de ejecución en `.ia/mvp/tasks/pendientes/`.
Tu tarea principal tras la ejecución será revisar el código y confirmar los cambios para que se registre como aplicada.
