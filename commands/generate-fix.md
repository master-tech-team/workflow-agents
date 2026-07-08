---
description: Analiza el índice de fixes y prepara el brief YAML; el agente redacta el fix
argument-hint: "[-p proyecto] <descripción del problema>"
---

# /generate-fix

Descripción recibida:

```text
$ARGUMENTS
```

Ejecuta (motor `native`, sin IA embebida por defecto):

```bash
./tools/fixes-agent/generate-fix -m "$ARGUMENTS"
```

Agrega `-p <proyecto>` si el proyecto afectado es conocido; si no, deja que el script pregunte interactivamente.

El script crea un archivo borrador YAML de fix en `prompts/ai/fixes/<proyecto>/pending/FX-YYYYMMDD-HHmm-hash8-slug.yaml` y añade una entrada básica a `00-index.yaml` en estado `pending`. Luego imprime un brief. Tú (el agente de IA) debes:

- Completar la información detallada del fix en el archivo YAML borrador (pasos mecánicos, plan de verificación, archivos permitidos a modificar, etc.).
- Responder claramente al usuario explicando qué resolverá este fix.
