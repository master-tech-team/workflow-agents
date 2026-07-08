---
description: Analiza el indice de fixes y prepara el brief YAML; el agente redacta el fix, no un sub-agente Gemini
argument-hint: "[-p proyecto] <descripcion del problema>"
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

Agrega `-p <proyecto>` si el proyecto afectado es conocido o se puede inferir del argumento; si no, deja que el script pregunte interactivamente.

El script no escribe el fix por sí mismo: imprime un brief con el índice actual (`00-indice.md`), los fixes existentes, un hash propuesto para clave nueva y el esquema YAML requerido. Tú (Claude Code) debes:

- Analizar si el problema está relacionado con un fix existente en el índice para versionarlo como sub-fix (`fx-<hash>.1-...` o `82.1-...`), o usar una clave nueva si no hay relación.
- Escribir el archivo YAML resultante en la subcarpeta del proyecto dentro de `fixes_dir` (ver `fixes-config.yaml`).
- Insertar la nueva entrada en `00-indice.md` en estado Pendiente bajo la prioridad correspondiente, preservando el resto del contenido.

Salida esperada para el usuario:

- ruta del archivo YAML creado;
- resumen breve de la clave elegida y por qué.

Solo agrega `--engine gemini` al comando si el usuario pide explícitamente delegar la redacción a un agente autónomo de Gemini/Antigravity (requiere `GEMINI_API_KEY`).
