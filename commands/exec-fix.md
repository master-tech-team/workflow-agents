---
description: Ejecuta un fix (YAML o Markdown legado); el agente actual implementa los cambios, no un sub-agente Gemini
argument-hint: "<clave del fix o ruta>"
---

# /exec-fix

Fix recibido:

```text
$ARGUMENTS
```

Ejecuta (motor `native`, sin IA embebida por defecto):

```bash
./tools/fixes-agent/exec-fix "$ARGUMENTS"
```

El script soporta tanto fixes `.yaml`/`.yml` (formato nativo de esta herramienta) como fixes legados en `.md` (si tu proyecto ya documentaba fixes en Markdown antes de adoptar esta herramienta) — detecta el formato por extensión, sin afectar el parser YAML. No implementa nada por sí mismo: imprime un brief (contexto, pasos mecánicos, plan de verificación, `can_modify`/`cannot_modify`). Tú (Claude Code) debes:

- Implementar el fix directamente con tus propias herramientas (Read/Edit/Bash), respetando estrictamente `can_modify`/`cannot_modify`.
- Verificar el cambio según el plan de verificación del brief.
- Marcar el resultado sin invocar ningún motor de IA:
  ```bash
  ./tools/fixes-agent/exec-fix "$ARGUMENTS" --mark-resolved   # o --mark-failed si no se pudo completar
  ```

Para fixes `.md`, `--mark-resolved`/`--mark-failed` actualiza el propio archivo (`**Estado:**`, `**Implementado:**`, fila nueva en la tabla de Bitácora) pero **no** toca el índice general `00-indice.md` — su tabla suele ser específica por proyecto; actualízala tú si aplica. Para fixes `.yaml`, sí mueve la entrada a `## Implementados` en el índice del `fixes_dir` configurado.

Salida esperada para el usuario:

- ID/ruta del fix ejecutado;
- estado final (Resuelto/Fallido);
- resumen breve de los cambios y archivos modificados;
- validación ejecutada o motivo por el que no se ejecutó.

Solo agrega `--engine gemini` al comando si el usuario pide explícitamente delegar la implementación a un agente autónomo de Gemini/Antigravity (requiere `GEMINI_API_KEY`); ese modo sigue siendo interactivo (pide confirmaciones y/n).
