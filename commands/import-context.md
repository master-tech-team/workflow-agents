---
description: Importa fixes de una versión anterior convirtiéndolos a la nueva nomenclatura
argument-hint: "<ruta al directorio de fixes anteriores>"
---

# /import-context

Ruta recibida:

```text
$ARGUMENTS
```

Ejecuta:

```bash
./tools/fixes-agent/import-context "$ARGUMENTS"
```

Este script escanea el directorio indicado, convierte los fixes heredados (incluyendo números y formatos Markdown/YAML legados) al nuevo formato con hash y nomenclatura `FX-YYYYMMDD-HHmm-hash8-slug.yaml`, los clasifica en las carpetas de estado (`pending/`, `implemented/` o `archived/`), los registra en `00-index.yaml` y genera un reporte detallado en `prompts/ai/fixes/import-report-YYYYMMDD-hash.yaml`.
