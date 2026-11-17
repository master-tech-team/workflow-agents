---
name: apply-planning-task
description: "Detecta automáticamente la siguiente tarea pendiente del MVP en orden de ejecución (o la tarea especificada), codifica la solución, crea pruebas unitarias, ejecuta validaciones y solicita la revisión y confirmación del desarrollador antes de marcarla como aplicada."
---

# Apply Planning Task

Esta skill está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutar esta skill, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[apply-planning-task-prompt.yaml](../../shared/prompts/fixes/apply-planning-task-prompt.yaml)

## Instrucciones de Ejecución
1. Detecta la siguiente tarea pendiente en `.ia/mvp/tasks/pendientes/` según su orden secuencial `execution_order` (o la tarea solicitada).
2. Lee el brief técnico, codifica los cambios permitidos, crea/actualiza pruebas unitarias y corre las validaciones.
3. Presenta los cambios al desarrollador para su revisión y confirmación.
4. Tras la confirmación, actualiza los registros, mueve el archivo a `.ia/mvp/tasks/aplicadas/` y actualiza el índice y la bitácora.
