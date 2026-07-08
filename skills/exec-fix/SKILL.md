---
name: exec-fix
description: "Ejecuta de forma segura un fix en formato YAML aplicando las instrucciones."
---

# Ejecutar Fix

Este comando lee el archivo YAML correspondiente a la clave proporcionada, aplica restricciones de seguridad de escritura sobre los archivos detallados en `can_modify` del YAML, y ejecuta de forma autónoma la solución del problema usando Antigravity. Al terminar, pregunta el resultado para actualizar su estado a 'Resuelto'.

## Ejecución

Cuando el usuario escribe `/exec-fix <clave>`, debes ejecutar:
```bash
./tools/fixes-agent/exec-fix <clave>
```
e interactuar en la terminal para aplicar y confirmar la resolución.
