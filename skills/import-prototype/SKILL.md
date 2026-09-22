---
name: import-prototype
description: "Implementa prototipos fieles en web React, desktop React con Tauri y móvil React Native, ubicando cada pantalla en su app y reutilizando lo existente. No modifica la capa Tauri."
---

# Import Prototype

Lee y sigue el [prompt compartido](../../shared/prompts/fixes/import-prototype-prompt.yaml).
Resuelve el enlace respecto a este archivo. El prompt contiene todas las reglas de la skill;
no requiere consultar el proyecto Consulta ni ejecutar otras skills.

Interpreta la solicitud como origen (`source`), destino (`target`), plataforma (`platform`: web, desktop o mobile) y alcance (`scope`).
Implementa el resultado en el código del proyecto destino siguiendo las instrucciones del prompt.

El destino es preferentemente la raíz de la aplicación; detecta dentro el paquete frontend y su código real. También acepta una ruta directa al frontend. El alcance `todo` cubre la interfaz completa de la aplicación y plataforma elegidas, sin ampliar el trabajo a otras apps, backend ni Tauri.
