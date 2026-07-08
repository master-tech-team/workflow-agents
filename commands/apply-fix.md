---
description: Aplica un fix (YAML o Markdown legado); el agente actual implementa los cambios
argument-hint: "<clave del fix o hash corto>"
---

# /apply-fix

Fix/Hash recibido:

```text
$ARGUMENTS
```

Ejecuta (motor `native`, sin IA embebida por defecto):

```bash
./tools/fixes-agent/apply-fix "$ARGUMENTS"
```

El script busca el archivo de fix con el hash corto en `prompts/ai/fixes/**` e imprime un brief con el contexto, pasos de implementación, plan de verificación, y restricciones de archivos (`affected_paths` / `out_of_scope`). Tú (el agente de IA) debes:

- Implementar el fix directamente en el código usando tus herramientas de edición de archivos, respetando estrictamente las restricciones de seguridad.
- Ejecutar las validaciones, pruebas o compilación indicadas en el brief.
- Marcar el fix como resuelto tras completarlo exitosamente:
  ```bash
  ./tools/fixes-agent/apply-fix "$ARGUMENTS" --mark-resolved
  ```
  Esto moverá el archivo a la subcarpeta `implemented/`, actualizará su estado en `00-index.yaml` a `implemented`, y registrará los metadatos de implementación (rama, commit, archivos modificados) en la propiedad `implementation_record` del archivo YAML.
- Si no se pudo completar, marcarlo como fallido:
  ```bash
  ./tools/fixes-agent/apply-fix "$ARGUMENTS" --mark-failed
  ```
