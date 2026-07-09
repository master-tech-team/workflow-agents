---
name: apply-fix
description: "Busca un fix por clave/hash, lee el brief del fix, codifica los cambios respetando can_modify/cannot_modify, valida, mueve el YAML a implemented/, registra metadatos de ejecución e indexa"
---

# Apply Fix

Esta skill está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutar esta skill, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[apply-fix-prompt.yaml](../../shared/prompts/fixes/apply-fix-prompt.yaml)

## Instrucciones de Ejecución
1. Lee las especificaciones del archivo YAML del prompt compartido para entender los parámetros de entrada requeridos.
2. Ejecuta los pasos indicados en las instrucciones del prompt.
3. Guarda el resultado en el directorio de resultados correspondientes.
