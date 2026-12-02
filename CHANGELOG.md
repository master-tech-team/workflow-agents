# Changelog — workflow-agents (Skills-Fixes)

Todas las versiones relevantes de este paquete se documentan aquí y en [`releases.json`](releases.json) (fuente estructurada para `check-updates` y `notify-release`).

## [1.6.0] — 2026-12-01
### Corregir y relanzar un despliegue fallido desde Telegram (`/apply-implementation <nombre> redeploy`)
- **Nuevo `mode: redeploy`** en `/apply-implementation` (paso 7.2): solo para implementaciones ya integradas con despliegue fallido (`ready_to_release` y `release.executed` con `result: failed`). Diagnostica la ejecución fallida con salidas filtradas (`gh run view <id> --log-failed` + `grep`/`tail`), aplica la corrección mínima en `hotfix/<nombre>-deploy` desde la rama base, valida el scope afectado y pide confirmación explícita (causa, archivos y `git diff --stat`; en remoto con `telegram-bridge ask`, opciones `Sí, subir y relanzar` / `Pausar`) antes de integrar a la rama base y a producción. Si el despliegue queda bien, completa el cierre (`released`, correo de casos de uso y commit). Eventos `redeploy_started`, `redeploy_fix_ready`, `redeploy_succeeded` / `redeploy_failed`.
- **Seguridad primero**: la corrección nunca debilita controles (no desactiva `npm audit`, no baja `--audit-level`, no usa `--force` con saltos de versión mayor sin validar, no salta pruebas). Si la única salida es aceptar un riesgo o la causa es ajena/compleja, devuelve la pregunta al desarrollador.
- **Aviso con botones**: cuando el despliegue falla (paso 7, subpaso 3) con `remote.enabled` y `blocked` en `notify_on`, `telegram-bridge notify --action redeploy` envía `[🛠 Corregir y relanzar]` y `[⏸ Lo reviso en la compu]` vía daemon (callback `<req_id>:redeploy` asociado al proyecto e implementación exactos; el botón sobrevive a reinicios del daemon). Sin daemon, el aviso incluye el comando local.
- **Daemon**: solo lanza la corrección si `allow_remote_release: true` (si no, indica hacerlo desde la compu), ignora pulsaciones repetidas mientras hay una corrección en curso (marcador `redeploy-running/` en el runtime dir con pid del agente) y respeta el nuevo tope `implementations.remote.max_redeploy_attempts` (default 2). `/status` marca `[CORRIGIENDO DESPLIEGUE]`.
- **`watch`**: detecta el despliegue fallido y ofrece los mismos botones antes del flujo de release.
- `telegram-bridge configure` / `/config-telegram` aceptan `--max-redeploy-attempts`.

## [1.5.1] — 2026-12-01
### Telegram: lanzamiento de sesiones con ruta absoluta del CLI del agente
- El daemon resuelve el ejecutable de `agent_command` (p. ej. `claude`) a ruta absoluta con un PATH ampliado (`~/.local/bin`, `~/.claude/local`, Homebrew, `/usr/local/bin`, npm/bun/volta y el binario de la extensión de VS Code). Corrige `[Errno 2] No such file or directory: 'claude'` al relanzar sesiones o liberar desde Telegram.
- Las sesiones lanzadas (daemon, `watch` y release remoto) heredan el PATH ampliado (`git`, `gh`, `node`).
- `telegram-bridge configure` guarda `agent_command` con la ruta absoluta cuando la encuentra; si el ejecutable no existe, el log lo explica.

## [1.5.0] — 2026-12-01
### Comunicación remota vía Telegram y registro de instalaciones con avisos de actualización
- **Configuración guiada (`/config-telegram` y `telegram-bridge configure`)**: solicita los datos necesarios, guarda credenciales en `.env.telegram` (`0600` + `.gitignore`), detecta `chat_id`, actualiza `fixes-config.yaml` y envía mensaje de prueba.
- **Escucha automática en segundo plano multi-proyecto (`telegram-bridge daemon`)**: daemon compartido por token de bot en `~/.workflow-agents/telegram-daemons/<hash>/`. Varios proyectos pueden correr implementaciones en paralelo con el mismo bot sin conflictos `HTTP 409`, con prefijo `[proyecto · implementación]`, enrutamiento por botón o `Reply`, `/status` consolidado, `/pause [proyecto]`, `/resume` y `/stop`.
- **Registro de instalaciones y versionado (`packages/fixes/install.js`)**: registra versión instalada en el proyecto (`.ia/shared/fixes/.installed-version.json`), en el registro local de la máquina (`~/.workflow-agents/installations.json`) y en el registro central de instaladores (configurable por archivo compartido o webhook opcional).
- **Verificador de actualizaciones (`check-updates` y `/check-updates`)**: detecta nuevas versiones (local o desde GitHub), muestra qué hay de nuevo y pregunta si deseas actualizar.
- **Notificador de nuevas versiones (`notify-release`)**: lista instaladores y sus versiones, sincroniza suscriptores de Telegram (`/subscribe`) y anuncia nuevas versiones con changelog por Telegram o correo SMTP.

## [1.4.0] — 2026-11-27
- Lotes de fixes S/M consecutivos del mismo scope en un mismo subagente y `context-pack.md` por implementación.
- Criterio permanente **seguridad primero** en todos los comandos y análisis obligatorio de vulnerabilidades en `/apply-fix`.

## [1.3.0] — 2026-11-19
- Presupuesto de carga por sesión (`session_budget_points`, tallas S/M/L/XL) y límite duro `max_fixes_per_session`.
- Envío de casos de uso al equipo de QA vía SMTP (`send-release-report`) tras liberar una implementación.

## [1.2.0] — 2026-11-16
- Capa de implementaciones multi-fix (`/generate-implementation`, `/apply-implementation`, `/show-implementations`).
