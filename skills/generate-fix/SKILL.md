---
name: generate-fix
description: "Genera un prompt técnico en formato YAML a partir de una descripción."
---

# Generar Fix

Este comando invoca la herramienta para analizar el índice de fixes, buscar similitudes, generar el archivo YAML estructurado con el prompt técnico para Claude e indexarlo en el repositorio.

## Ejecución

Cuando el usuario escribe `/generate-fix <descripción>`, debes ejecutar:
```bash
./tools/fixes-agent/generate-fix -m "<descripción>"
```
y mostrar la explicación y la ruta del archivo YAML creado.
