---
description: Planifica una funcionalidad completa como implementación con nombre corto; genera o adopta sus fixes en orden de dependencias y crea su manifiesto de control
argument-hint: "[nombre-corto] <descripción de la funcionalidad> [adoptar: hash1 hash2 ...] | <nombre-corto> remote-request:<ruta>"
---

# /generate-implementation

Parámetros recibidos:

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/generate-implementation-prompt.yaml](file:///.ia/shared/fixes/generate-implementation-prompt.yaml)

Interpreta los argumentos recibidos como inputs del prompt:
- `implementation_name`: la primera palabra si está en kebab-case (ej. `renta-departamentos`); si no, déjalo vacío para que se proponga uno.
- `description`: el resto del texto.
- `adopt_fixes`: los hashes que aparezcan después de `adoptar:` (si los hay).
- `remote_request_file`: la ruta que siga a `remote-request:` (la agrega el daemon de Telegram al lanzar `/new`). En ese caso la descripción NO viene en los argumentos: se lee del archivo JSON indicado (campo `description`) y el prompt corre en modo remoto (sección "Modo remoto").
