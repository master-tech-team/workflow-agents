# Changelog — workflow-agents (Skills-Fixes)

Todas las versiones relevantes de este paquete se documentan aquí y en [`releases.json`](releases.json) (fuente estructurada para `check-updates` y `notify-release`).

## [1.10.0] — 2026-12-08
### Menos tokens por fix: backlog de seguridad consolidado, mapa de código y economía de contexto
Medición en un proyecto real: cada fix costaba ~4,5M tokens de entrada (42 llamadas con ~87k de contexto medio); el 25% de los fixes eran derivados de seguridad, ~20% del costo era exploración de código y ~28% el contexto base repetido en cada llamada.
- **Backlog de seguridad**: los hallazgos Medios/Bajos fuera del alcance o preexistentes ya no abren un fix cada uno. Bajo una implementación van a `security-backlog.md` y `/apply-implementation` los corrige al final en **un fix consolidado por scope** (paso 4.1, partido si saldría L/XL); el release exige el backlog vacío. Fuera de una implementación se agrupan en un solo fix derivado. Los Críticos/Altos siguen con su fix propio. Nuevo estado `backlog` en `security_review`.
- **Mapa de código**: `generate-fix` registra `context.code_map` (rutas y rangos de líneas ya analizados, helpers a reutilizar, prueba patrón) y `apply-fix` empieza por esos rangos. `generate-implementation` divide también los L con más de ~8 archivos o que cruzan dos componentes. El context-pack pide rangos de líneas.
- **Economía de contexto en apply-fix**: lecturas por rango (`grep -n` + `sed -n`), edición con reemplazo exacto en vez de reescribir archivos con heredoc/python/Write, pruebas focalizadas mientras se itera y la suite completa una vez al final.
- **Tope por fix**: `implementations.subagent_max_tool_calls` (default 60); al alcanzarlo el subagente devuelve `necesita_decision` con lo hecho y cómo dividir el fix.
- **Prompts más livianos**: el checklist del paso 5.1 pasa a `security-checklist.md` (se lee solo la sección de la superficie tocada) y las secciones 7.1–7.3 (correo de casos de uso, `redeploy`, `release-batch`) a `apply-implementation-release-prompt.yaml`, que solo se lee al liberar (−15 KB en cada sesión que aplica fixes).
- `fixes-config.yaml.example` documenta `subagent_model_by_size` y `subagent_max_tool_calls`.

## [1.9.1] — 2026-12-07
### Sugerencias de Telegram como botones y release conjunto por proyecto
- **`/release <proyecto>`** (sin nombre): release conjunto de todas las implementaciones `ready_to_release` del proyecto con control remoto. Lista las incluidas y las excluidas (despliegue fallido → `/redeploy`; control local → `/take`) y se confirma con el texto exacto **`LIBERAR TODO <proyecto>`** (vale 5 min; máximo 10). Lanza **una sola sesión** `/apply-implementation <n1> <n2>… release-batch` que las integra en la rama base (merge `--no-ff` de cada una; una con conflicto se excluye sin afectar a las demás), valida, hace un solo fast-forward a producción y **un solo despliegue**, y marca todas `released` (evento `released` con `batch`, correo de casos de uso por implementación, un commit de cierre). Si el despliegue falla, todas quedan `ready_to_release` con el fallo registrado. Requiere `allow_remote_release`. En `/help`, un proyecto con 2+ listas sugiere el release conjunto con botón (el botón solo pide la confirmación).
- El daemon (`/help`, `/release`) y `release-batch` leen el manifiesto desde la rama de cada implementación cuando la copia del árbol de trabajo (en la rama de otra) está desactualizada: antes una implementación lista en su rama aparecía como `planned`.
- Nuevo modo **`release-batch`** de `/apply-implementation` (paso 7.3 del prompt), también usable en local: `/apply-implementation <n1> <n2> release-batch`.
- **`/help`**: cada sugerencia con un comando ejecutable trae su botón, que lo ejecuta igual que si se escribiera: **▶ /run**, **📲 /take** (implementaciones con control local), **🚀 /release** (solo pide la confirmación `LIBERAR <nombre>`, no libera) y **🛠 /redeploy** (despliegue fallido, con `allow_remote_release`). Las que necesitan texto (`/answer`, `/new`) siguen como comando para copiar. Máximo 8 botones.
- **`/take`** (escrito o desde el botón): al transferir el control, o si ya era remoto, ofrece el botón **▶ /run <proyecto> <nombre>**.

## [1.9.0] — 2026-12-05
### Petición libre desde Telegram (/exec) y supervisor que mantiene viva la escucha
- **`/exec [proyecto] <petición…>`** (alias `/libre`): ejecuta cualquier pedido con el agente CLI del proyecto (derivado de `agent_command`, o `exec_command` con `{prompt}`) para destrabar una situación, y envía a Telegram su resumen final. `/execs` lista las en curso y recientes; `/exec_stop [id]` detiene una y envía su salida parcial. Fail-closed con `implementations.remote.allow_remote_exec: true`; sin shell; tope `exec_timeout_min` (default 60); máximo 2 en paralelo; archivos `0600` en `exec/` del runtime dir. Sobreviven a un reinicio de la escucha: al volver, recoge su resultado.
- **Supervisor `telegram-bridge supervise install|uninstall|status|tick`**: LaunchAgent de launchd que cada 60 s relanza la escucha si se cayó o si su latido lleva > 5 min sin actualizarse (proceso colgado), y avisa por Telegram cuando fue una caída o un cuelgue. Reemplaza al LaunchAgent manual que solo corría `daemon start` cada 5 min.
- **`/restart`** reinicia la escucha (la relanza el supervisor); **`/stop`** ahora deja el supervisor en pausa hasta un `daemon start` explícito en la compu.
- La escucha no se cierra sola mientras algún proyecto tenga `allow_remote_exec: true` o haya peticiones libres en curso.

## [1.8.3] — 2026-12-05
### Cambios sin commit al arrancar desde Telegram: commit o pausa con botones, sin trabarse
- `/run`, `/new` y los botones que inician sesiones (▶ Iniciar implementación, sugerencias de `/help`, presupuesto, `/answer`) ya no se rechazan cuando el árbol tiene archivos versionados con cambios sin commit. El daemon envía la lista de archivos con **[💾 Hacer commit y continuar]** y **[⏸ Pausar (lo reviso en la compu)]** y **no espera la respuesta**: los demás proyectos y comandos siguen funcionando, y la pregunta abierta no retiene el proyecto en la escucha.
- **Commit y continuar**: commit local en la rama actual con `git add -u` (cambios y borrados de archivos versionados; nunca agrega archivos sin versionar ni hace push), mensaje `chore: guarda cambios pendientes antes de iniciar|planear <nombre>`. Después repite la acción original con todas sus validaciones. No se hace si hay una sesión viva en el proyecto; si un hook rechaza el commit, avisa el motivo y no lanza nada.
- **Pausar**: no toca nada e indica el comando para repetir. Los botones expiran a las 24 h.
- Corrección: el aviso "Manifiesto con YAML inválido" ya no escapa dos veces el texto.

## [1.8.2] — 2026-12-05
### El daemon de Telegram ya no se cae por un manifiesto con YAML inválido
- **Causa**: el daemon revisa los `implementation.yaml` de los proyectos que escucha. Si leía uno mientras una sesión lo reescribía (o uno con un valor sin comillas que contiene `: `), PyYAML lanzaba `ParserError`/`ScannerError` en `prune_finished_projects`, el daemon terminaba ("[DAEMON] Finalizado") y Telegram quedaba sin escucha hasta el siguiente `daemon start`.
- **Lectura tolerante** (`load_yaml_file`): nunca lanza. Relee hasta 4 veces (0,5 s entre intentos) para esperar a que termine una escritura en curso; si sigue inválido, **autocorrige** los daños reconocibles (valor plano con `: ` → se encomilla, incluidas sus líneas de continuación; tabuladores de sangría; bytes nulos/BOM) y, si no puede, usa el parser ligero y lo avisa una sola vez en `daemon.log` (`[YAML]`).
- **Reparación en disco segura**: solo se guarda si el archivo lleva ≥ 10 s sin cambios y nadie lo modificó durante la reparación (escritura atómica). El original queda en `~/.workflow-agents/yaml-backups/` (fuera del repo).
- **Lectura-modificación-escritura** (`/answer`, `/take`, `/local`, `/done`, `/cancel`, decisiones, `session control`, `configure`): usan la misma lectura con reparación y, si el archivo no se puede reparar, no lo tocan (nunca se reescribe con datos vacíos) y avisan por Telegram "Manifiesto con YAML inválido".
- **Bucle del daemon protegido**: cualquier error inesperado de una vuelta se registra como `[WARN] Error en el bucle del daemon (se reintenta)` y el daemon sigue escuchando.

## [1.8.1] — 2026-12-02
### Avisos de avance entre fixes por Telegram
- **Evento `progress`** en `implementations.remote.notify_on` (incluido en el default de `configure` / `/config-telegram`): con control remoto, `/apply-implementation` envía `notify --level progress` al empezar cada fix (`⏳ Fix <orden>/<total>: <título>`) y al cerrarlo tras el push (`Avance <n>/<total>` con commit, consumo de la sesión y siguiente fix). Se omite el de cierre en el último fix o al agotar el presupuesto (lo cubren "Listo para release" y "Presupuesto agotado"). No aplica a sesiones locales con espejo.
- `notify --level progress` no marca la sesión como "avisó": el vigilante del daemon sigue reportando "Sesión interrumpida" si la sesión muere después de un aviso de avance.

## [1.8.0] — 2026-12-02
### Administración completa desde Telegram y preguntas de la compu respondibles desde los dos lados
- **Espejo local**: con `control: local`, `remote.enabled` y `implementations.remote.local_mirror` (default `true`), cada pregunta de una sesión en la compu se hace a la vez en el chat y en Telegram. `ask --mirror-local --req-id <id>` corre en segundo plano (imprime `[ASK] req_id=…` en stderr). Gana la primera respuesta: desde Telegram, el `ask` termina con `channel: telegram`; desde el chat, `telegram-bridge request resolve <id> --answer "…"` libera al `ask`, retira los botones ("Respondida en la compu") y devuelve `already_answered` si Telegram ya había ganado. `request cancel` retira la pregunta y `request status` la consulta (para CLIs que no reactivan la sesión). Funciona con daemon y sin él (el `ask` directo revisa la resolución local entre sondeos cortos).
- **Avisos espejo**: las sesiones locales también envían a Telegram los avisos de `notify_on`. El de presupuesto agotado trae `[📲 Pasar a Telegram y continuar]` (`/take` + `/run`) y `[🖥 Sigo en la compu]`; el de despliegue fallido sugiere `/take` + `/redeploy` en vez del botón.
- **Nuevos comandos del daemon**: `/info`, `/pending` (reenvía las preguntas abiertas y lista las decisiones guardadas), `/answer`, `/done`, `/kill` (solo sesiones lanzadas por el daemon), `/local`, `/release` (→ `LIBERAR <nombre>`), `/redeploy` y `/cancel` (confirmación textual `CANCELAR <nombre>` en 5 min). Los que editan el manifiesto no lo hacen con una sesión viva de esa implementación y hacen commit solo del manifiesto. Menú del bot y `/help` actualizados.
- Una respuesta desde Telegram a una pregunta local cuya sesión ya terminó se guarda en `pending_decision` sin intentar relanzar (la aplica la siguiente sesión, o `/take`).
- `LIBERAR` registra y libera una implementación remota `ready_to_release` aunque no estuviera en la escucha, y se rechaza si hay una sesión corriendo en el proyecto.
- Las rutas de proyecto se comparan resolviendo enlaces simbólicos (p. ej. `/var` → `/private/var` en macOS), en sesiones, botones y respuestas.
- `configure` / `/config-telegram`: `--local-mirror` (default `true`) y opción de completar solo las claves nuevas de una configuración existente.

## [1.7.2] — 2026-12-02
### El daemon de Telegram ya no se cae por un error de red al responder
- **Mensajes aislados en el daemon**: un error al procesar un mensaje (p. ej. `[Errno 54] Connection reset by peer` al contestar `/status`) tumbaba el daemon compartido: la respuesta se perdía y nadie escuchaba Telegram hasta el siguiente `daemon start`. Ahora se registra como `[WARN] Error procesando update` en `daemon.log` y el daemon sigue.
- **Reintentos en `TelegramClient.call`**: hasta 2 reintentos con espera creciente ante errores de red pasajeros (`URLError`, conexión reiniciada, timeout) y HTTP 5xx. `getUpdates` no se reintenta ahí (ya lo hace el bucle) ni los 4xx. Un reintento de `sendMessage` puede duplicar un mensaje; se prefiere a perderlo.
- **Respuestas guardadas antes del acuse**: botones y respuestas por texto se registran (`complete_request`) antes de enviar el "Recibido", para que un fallo del acuse no pierda la decisión.

## [1.7.1] — 2026-12-02
### Sesiones remotas que no se quedan calladas y un solo daemon por bot
- **Corte de subagentes en `claude -p`**: el CLI detiene las tareas en segundo plano 10 min después del último turno; un fix L quedaba a medias y la sesión moría sin avisar. Las sesiones que lanza el daemon (y `watch`) heredan `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` vía `agent_env()`.
- **Vigilante de sesiones en el daemon**: cuando una sesión lanzada por el daemon termina sin haber enviado ningún aviso/pregunta (`notices/` en el runtime dir, lo escriben `notify` y `ask`) o deja el árbol sucio, envía "Sesión interrumpida" con avance, último commit y archivos, y botones `[♻ Guardar lo hecho en stash y relanzar]` / `[⏸ Lo reviso en la compu]`. El stash (`git stash push -u`) es reversible. Avisa una vez si una sesión viva pasa 90 min sin commits ni cambios del manifiesto.
- **Un solo daemon por bot**: el daemon solo borra `daemon.pid` si es suyo (antes un daemon viejo dejaba sin registro al vigente y el siguiente `daemon start` arrancaba un duplicado → `HTTP 409` toda la noche); `daemon start` adopta un daemon vivo sin registro; `daemon run` no arranca si otro es dueño y se retira si deja de serlo; `daemon stop` espera y fuerza con SIGKILL; ante `HTTP 409` > 90 s elimina duplicados locales del mismo runtime dir o avisa (cada hora) que otro equipo usa el bot.
- **`/apply-implementation`**: recupera trabajo a medias de una sesión interrumpida (stash + evento `interrupted_session_recovered` + rehacer el fix); con remoto activo, cambios ajenos se preguntan con `ask` (stash/pausa) y toda detención se avisa por Telegram.

## [1.7.0] — 2026-12-01
### Crear y lanzar implementaciones desde Telegram, canal de control y `/help` con sugerencias
- **Descubrimiento de proyectos**: el daemon conoce los proyectos de la máquina con `remote.enabled` y el mismo bot (huella del token) aunque no tengan implementación activa, vía `known_projects.json` (alimentado por `daemon start`, `configure` y `session start`) y `~/.workflow-agents/installations.json`. Desde Telegram solo se aceptan nombres de proyecto, nunca rutas.
- **`/new <proyecto> <nombre> <descripción>`**: con `implementations.remote.allow_remote_create: true` (default `false`) lanza `/generate-implementation` en modo remoto tras validar slug, unicidad (carpeta y rama), longitud (≤ 2000), rama base, árbol limpio y una sola sesión por proyecto. Sin shell: la descripción va en un JSON `0600` del runtime dir (`remote-request:{request_file}` y `WORKFLOW_AGENTS_REQUEST_FILE`). Nueva plantilla `generate_command` (default derivada de `agent_command`).
- **`/generate-implementation` remoto**: trata la descripción como datos, pregunta solo vía `telegram-bridge ask` (siempre con `pause`; si vence, deja `planned` con `pending_decision.stage: planning`), mantiene el commit del plan en la rama base y envía el resumen con `notify --action start_impl` → `[▶ Iniciar implementación]` / `[⏸ Dejar planificada]` (botón persistente entre reinicios).
- **`/run <proyecto> <nombre>`**: lanza `/apply-implementation` para `planned|in_progress|blocked` con control remoto, árbol limpio y sin otra sesión viva; la registra en `projects.json`.
- **Canal de control** (`control: remote|local`, `control_since`, `control_by` en el manifiesto): lo iniciado en Telegram se administra allí y lo local en la compu. Las sesiones del daemon llevan `WORKFLOW_AGENTS_CHANNEL=telegram`. El daemon rechaza `/run`, botones, `LIBERAR` y redeploy sobre implementaciones locales; `/take <proyecto> <nombre>` transfiere a remoto (commit solo del manifiesto) y `/apply-implementation <nombre> control-local` a local. Manifiestos sin `control`: `remote` si están en `projects.json`, si no `local`. `show-implementations` muestra el canal.
- **`/help [proyecto]`**: comandos con sintaxis y sugerencias de próximas ejecuciones por prioridad (decisiones, releases, `/run`, `/take`, `/new`), con botones solo para `/run`; troceado al límite de Telegram. `/projects` lista proyectos e implementaciones. El menú del bot se registra con `setMyCommands`.
- **Marcadores de sesión** (`sessions/` en el runtime dir, pid o heartbeat) y nuevo subcomando `telegram-bridge session start|stop|control`.
- `configure` / `/config-telegram`: `--allow-remote-create` (pregunta explícita, default no) y `--generate-command`.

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
