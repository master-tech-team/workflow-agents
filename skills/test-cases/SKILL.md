---
name: test-cases
description: "Identifica un proyecto/módulo del espacio de trabajo por su nombre, escanea su código fuente y genera/extrae los casos de uso principales y de borde para que los testers los validen."
---

# Test Cases

Esta skill está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutar esta skill, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[test-cases-prompt.yaml](../../shared/prompts/fixes/test-cases-prompt.yaml)

## Instrucciones de Ejecución
1. Lee las especificaciones del archivo YAML del prompt compartido para entender los parámetros de entrada requeridos.
2. Identifica el proyecto y analiza el código fuente.
3. Guarda el resultado de los casos de uso en `.ia/results/tests/<proyecto>/casos-uso-testers.md`.
