# Plan de Construcción MVP - {{PROJECT_NAME}}

Este documento es el índice maestro de las tareas de ingeniería planificadas para la construcción del MVP del proyecto.

- **Stack Tecnológico**: {{TECH_STACK}}
- **Documentación Base**: {{DOCS_SOURCE}}
- **Total de Tareas**: {{TOTAL_TASKS}}

---

## Tareas Planificadas (Orden de Ejecución)

| Orden | ID de Tarea | Capa / Módulo | Estado | Título | Prerrequisitos |
|---|---|---|---|---|---|
{{TASK_ROWS}}

---

## Flujo de Trabajo

1. Ejecuta `/apply-planning-task` para que el agente tome de forma automática la siguiente tarea pendiente en orden secuencial.
2. El agente aplicará el código y ejecutará las pruebas unitarias automáticas.
3. Tu rol como desarrollador será **revisar el código** y **confirmar los cambios**.
4. Una vez confirmado, la tarea se moverá a `.ia/mvp/tasks/aplicadas/` y pasará a ser parte del contexto del proyecto.
