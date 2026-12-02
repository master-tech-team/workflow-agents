---
description: Comienza o continúa una implementación en su rama (la crea o se cambia a ella), aplica sus fixes en orden con un commit por fix y, al terminar, integra, sube y despliega a producción previa confirmación
argument-hint: "[nombre-corto] [one|release|notify|redeploy]"
---

# /apply-implementation

Parámetros recibidos:

```text
$ARGUMENTS
```

Esta herramienta está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutarla, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[.ia/shared/fixes/apply-implementation-prompt.yaml](file:///.ia/shared/fixes/apply-implementation-prompt.yaml)

Interpreta los argumentos recibidos como inputs del prompt:
- `implementation_name`: la primera palabra (si no es `one`, `release`, `notify` ni `redeploy`).
- `mode`: `one`, `release`, `notify` o `redeploy` si aparecen; si no, `continue`.
  - `redeploy`: solo para una implementación ya integrada cuyo despliegue falló (`ready_to_release` con `release.executed` fallido): diagnostica, corrige en `hotfix/<nombre>-deploy`, pide confirmación y relanza el despliegue (paso 7.2 del prompt). Tope remoto: `implementations.remote.max_redeploy_attempts` (default 2).
