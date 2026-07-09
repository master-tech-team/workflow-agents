---
description: Busca un fix por clave/hash, lee el brief del fix, codifica los cambios respetando can_modify/cannot_modify, valida, mueve el YAML a implemented/, registra metadatos de ejecución e indexa
argument-hint: "<clave del fix o hash corto>"
---

# /apply-fix

Fix/Hash recibido:

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/apply-fix-prompt.yaml](file:///.ia/shared/fixes/apply-fix-prompt.yaml)

Asegúrate de pasar los argumentos recibidos como inputs al prompt:
- `fix_key`: "$ARGUMENTS"
