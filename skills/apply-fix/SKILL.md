---
name: apply-fix
description: "Aplica un fix (YAML o Markdown legado): el agente actual implementa los cambios."
---

# Aplicar Fix

Por defecto (motor `native`) este comando NO invoca ningún modelo externo. Busca el fix por su hash o clave e imprime un brief con el contexto, los pasos mecánicos y las restricciones de archivos (`affected_paths` y `out_of_scope`). **Tú** (el agente de IA) debes implementar el fix y verificarlo.

## Ejecución

Cuando el usuario escribe `/apply-fix <hash>`:
1. Ejecuta:
   ```bash
   ./tools/fixes-agent/apply-fix <hash>
   ```
2. Lee el brief impreso e implementa el fix en los archivos permitidos.
3. Ejecuta el plan de validación.
4. Marca el resultado:
   ```bash
   ./tools/fixes-agent/apply-fix <hash> --mark-resolved
   # o --mark-failed si no se pudo completar
   ```
