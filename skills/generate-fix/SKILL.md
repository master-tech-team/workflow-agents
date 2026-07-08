---
name: generate-fix
description: "Analiza el índice de fixes y prepara el brief YAML: el agente actual lo redacta, no un sub-agente Gemini."
---

# Generar Fix

Por defecto (motor `native`) este comando NO invoca ningún modelo externo. Escanea `00-indice.md` y los fixes existentes, calcula la clave de versión propuesta (nueva o sub-versión de un fix relacionado) e imprime un brief con el esquema YAML requerido. **Tú** (el agente que atiende esta sesión) debes analizar la relación con fixes previos, escribir el archivo YAML final y actualizar `00-indice.md` con tus propias herramientas.

## Ejecución

Cuando el usuario escribe `/generate-fix <descripción>`:
1. Ejecuta:
   ```bash
   ./tools/fixes-agent/generate-fix -m "<descripción>"
   ```
2. Lee el brief impreso (fixes existentes, índice actual, hash propuesto, esquema YAML).
3. Decide la clave de versión (nueva o sub-versión relacionada), escribe el archivo YAML en la subcarpeta del proyecto y actualiza `00-indice.md` tú mismo.
4. Muestra al usuario la ruta del archivo creado.

Solo usa `./tools/fixes-agent/generate-fix -m "<descripción>" --engine gemini` si el usuario pide explícitamente delegar la redacción a un agente autónomo de Gemini/Antigravity (requiere `GEMINI_API_KEY`).
