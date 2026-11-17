---
name: planning
description: "Lee la documentación del proyecto y, como equipo completo de ingeniería de desarrollo, genera las tareas ordenadas y estandarizadas del MVP bajo .ia/mvp/tasks/pendientes/ e indexa en 00-indice.md"
---

# Planning

Esta skill está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutar esta skill, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[planning-prompt.yaml](../../shared/prompts/fixes/planning-prompt.yaml)

## Instrucciones de Ejecución
1. Verifica que el proyecto esté definido leyendo la documentación disponible.
2. Como equipo completo de ingeniería (Arquitectura, Backend, Frontend, QA, DevOps), descompón el MVP en tareas atómicas y secuenciales.
3. Guarda las tareas generadas bajo `.ia/mvp/tasks/pendientes/` con numeración ordenada `TASK-01-...` y genera el índice `.ia/mvp/tasks/00-indice.md`.
