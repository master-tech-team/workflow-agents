---
description: Importa fixes de una version anterior marcandolos como Implementados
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

Este script no usa ningún modelo ni SDK externo: escanea el directorio indicado, copia los fixes a las carpetas del proyecto activo dentro de `fixes_dir` y los registra bajo `## Implementados` en `00-indice.md` para evitar repetir soluciones de versiones previas.

Salida esperada para el usuario:

- cantidad de fixes importados con éxito;
- resumen de cualquier advertencia o conflicto reportado por el script.
