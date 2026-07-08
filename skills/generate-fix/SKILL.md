---
name: generate-fix
description: "Analiza el índice de fixes y prepara el brief YAML: el agente actual lo redacta."
---

# Generar Fix

Por defecto (motor `native`) este comando NO invoca ningún modelo externo. Escanea `00-index.yaml` y los fixes existentes, calcula la clave de versión basada en hash propuesta, crea el borrador en la subcarpeta `pending/` del proyecto correspondiente, y actualiza el índice `00-index.yaml`.

## Ejecución

Cuando el usuario escribe `/generate-fix <descripción>`:
1. Ejecuta:
   ```bash
   ./tools/fixes-agent/generate-fix -m "<descripción>"
   ```
2. Lee el brief impreso.
3. Completa los campos detallados del archivo YAML borrador creado en `pending/` (por ejemplo, el alcance, los pasos, y la validación).
4. Muestra al usuario la ruta del archivo y explica brevemente qué corregirá este fix.
