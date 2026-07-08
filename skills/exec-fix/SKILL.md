---
name: exec-fix
description: "Ejecuta un fix (YAML o Markdown legado): el agente actual implementa los cambios, no un sub-agente Gemini."
---

# Ejecutar Fix

Por defecto (motor `native`) este comando NO invoca ningún modelo externo. Lee el fix (soporta tanto `.yaml`/`.yml` como fixes legados en `.md`, si tu proyecto ya documentaba fixes en Markdown antes de adoptar esta herramienta) e imprime un brief (contexto, pasos mecánicos, verificación, `can_modify`/`cannot_modify`). **Tú** (el agente que atiende esta sesión) debes implementar el fix directamente con tus propias herramientas de lectura/edición, respetando `can_modify`/`cannot_modify`.

Para fixes `.md`, `--mark-resolved`/`--mark-failed` actualiza el propio archivo (`**Estado:**`, `**Implementado:**`, fila en `## Bitacora`) pero NO toca el índice general `00-indice.md` — su tabla suele ser específica por proyecto; actualízalo tú si aplica.

## Ejecución

Cuando el usuario escribe `/exec-fix <clave>`:
1. Ejecuta:
   ```bash
   ./tools/fixes-agent/exec-fix <clave>
   ```
2. Lee el brief impreso e implementa el fix tú mismo (Read/Edit/Bash), respetando las restricciones de archivos.
3. Verifica el cambio según el plan de verificación del brief.
4. Marca el resultado sin invocar ningún motor:
   ```bash
   ./tools/fixes-agent/exec-fix <clave> --mark-resolved
   # o --mark-failed si no se pudo completar
   ```

Solo usa `./tools/fixes-agent/exec-fix <clave> --engine gemini` si el usuario pide explícitamente delegar la implementación a un agente autónomo de Gemini/Antigravity (requiere `GEMINI_API_KEY`).
