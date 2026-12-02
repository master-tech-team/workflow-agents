# Changelog — workflow-agents (Skills-Fixes)

Todas las versiones relevantes de este paquete se documentan aquí y en [`releases.json`](releases.json) (fuente estructurada para `check-updates` y `notify-release`).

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
