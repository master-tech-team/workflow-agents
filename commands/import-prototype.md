---
description: Implementa prototipos fieles en web React, desktop React con Tauri y móvil React Native, ubicando cada pantalla en su app y reutilizando lo existente. No modifica la capa Tauri.
argument-hint: "<origen> [proyecto destino] [web|desktop|mobile] [pantallas o alcance]"
---

# /import-prototype

Solicitud recibida:

```text
$ARGUMENTS
```

Lee y sigue el prompt autocontenido:
[.ia/shared/fixes/import-prototype-prompt.yaml](file:///.ia/shared/fixes/import-prototype-prompt.yaml)

Interpreta la solicitud completa, incluyendo mensajes de importación de proveedores, como
`source`, `target`, `platform` y `scope`. En solicitudes mixtas, asigna plataforma y aplicación
a cada grupo de pantallas. Infiere solo los destinos inequívocos.
Implementa el resultado en el proyecto destino; no te limites a describir un plan.

El destino es preferentemente la raíz de la aplicación; detecta dentro el paquete frontend y su código real. También acepta una ruta directa al frontend. El alcance `todo` cubre la interfaz completa de la aplicación y plataforma elegidas, sin ampliar el trabajo a otras apps, backend ni Tauri.
