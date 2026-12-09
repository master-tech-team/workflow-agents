# Skills-Fixes

**Un flujo de trabajo unificado de fixes técnicos versionados, portátil y optimizado para agentes de IA.**

Este paquete estandariza cómo un equipo de desarrollo diseña, documenta, aplica y valida correcciones técnicas (bugs, refactors, deuda técnica) utilizando herramientas de IA (Claude Code, Cursor, Codex, Gemini/Antigravity) de forma integrada y ordenada, centralizando todo en la carpeta unificada **`.ia/`** del proyecto.

Mantenido por **[Master Tech Team](https://mastertechteam.com)**.

---

## Índice

- [¿Qué es esto?](#qué-es-esto)
- [Instalación](#instalación)
  - [Método 1: Instalación Estructurada Automática (Recomendado)](#método-1-instalación-estructurada-automática-recomendado)
  - [Método 2: Instalación Manual](#método-2-instalación-manual)
- [Estructura de Carpetas Generada](#estructura-de-carpetas-generada)
- [Ciclo de Vida y Skills Disponibles](#ciclo-de-vida-y-skills-disponibles)
  - [0. Planificación Inicial del MVP (`planning`)](#0-planificación-inicial-del-mvp-planning)
  - [0.1. Construcción y Aplicación de Tareas MVP (`apply-planning-task`)](#01-construcción-y-aplicación-de-tareas-mvp-apply-planning-task)
  - [1. Importar Contexto Histórico (`import-context`)](#1-importar-contexto-histórico-import-context)
  - [2. Diseño de la Solución Técnica (`generate-fix`)](#2-diseño-de-la-solución-técnica-generate-fix)
  - [3. Programación y Validación (`apply-fix`)](#3-programación-y-validación-apply-fix)
  - [4. Casos de Uso para Testers (`test-cases`)](#4-casos-de-uso-para-testers-test-cases)
  - [5. Distribución de Prototipos (`import-prototype`)](#5-distribución-de-prototipos-import-prototype)
  - [6. Implementaciones de varios fixes (`generate-implementation`, `apply-implementation`, `show-implementations`)](#6-implementaciones-de-varios-fixes)
- [Esquema YAML de los Fixes](#esquema-yaml-de-los-fixes)
- [Modelo de Seguridad](#modelo-de-seguridad)
- [Licencia y Propiedad](#licencia-y-propiedad)

---

## ¿Qué es esto?

`Skills-Fixes` es una arquitectura de prompts y plantillas de resultados que funciona de manera directa con cualquier LLM / Agente de IA. A diferencia de las versiones anteriores basadas en scripts de Python y dependencias locales:
- **Cero dependencias**: Todo el comportamiento está definido en archivos de prompts estructurados en YAML (`.yaml`) y plantillas Markdown (`.md`).
- **Portabilidad absoluta**: Cualquier agente que lea el contexto del proyecto (como Claude Code, Cursor, Codex o Antigravity) puede ejecutar las tareas siguiendo las instrucciones escritas en los prompts compartidos.
- **Trazabilidad total**: Mantiene un índice maestro (`00-indice.md`) y bitácoras locales de ejecuciones e impacto funcional en cada módulo (scope) del repositorio.

---

## Instalación

### Método 1: Instalación Estructurada Automática (Recomendado)

El script de instalación (`packages/fixes/install.js`) automatiza el aprovisionamiento de las carpetas, la copia de prompts y plantillas, y la generación de los adaptadores de skill de acuerdo con tu entorno.

#### Pasos:

1. **Copiar las carpetas**:
   Copia las siguientes carpetas a tu proyecto destino manteniendo la misma jerarquía relativa:
   - `packages/fixes/` (donde reside `install.js`)
   - `shared/prompts/fixes/` (prompts base de las skills en formato YAML)
   - `shared/templates/results/` (plantillas de salida para los scopes)
   - `commands/` (comandos para los agentes)

   *O de forma más simple, clona o copia el repositorio completo.*

2. **Ejecutar el instalador**:
   Abre una terminal en la raíz de tu proyecto y ejecuta el script especificando:
   - **Argumento 1**: Carpeta de configuración de tu agente (ej: `.agents`, `.claude`, `.codex`). *Por defecto: `.agents`*.
   - **Argumento 2**: Carpeta raíz para configuración e IA del proyecto. *Por defecto: `.ia`*.

   ```bash
   # Estructura Estándar con Antigravity / Agents
   node packages/fixes/install.js .agents .ia

   # Estructura con Claude Code
   node packages/fixes/install.js .claude .ia

   # Estructura personalizada
   node packages/fixes/install.js .codex prompts
   ```

Las rutas de destino relativas se resuelven desde la carpeta actual de la terminal, incluso cuando el instalador está en otro repositorio. Las rutas absolutas se respetan. Sin argumentos, se crean `.agents` y `.ia` en la carpeta actual. El instalador muestra ambos destinos completos antes de copiar archivos.

Por ejemplo, desde PowerShell:

```powershell
cd C:\Users\Ivan\Documents\Proyectos\GitHub\consulta
node C:\Users\Ivan\Documents\Proyectos\GitHub\workflow-agents\packages\fixes\install.js .agents .ia
```

El script copiará los prompts base, las plantillas autocontenidas y generará los adaptadores de skill y los archivos de comandos (para Claude Code) ajustando las referencias de rutas a enlaces absolutos o relativos del proyecto de manera automática.

---

### Método 2: Instalación Manual

1. Crea las subcarpetas de los adaptadores de skill y comandos bajo el directorio de tu agente (ej. `.agents`):
   - `.agents/skills/generate-fix/SKILL.md`
   - `.agents/skills/apply-fix/SKILL.md`
   - `.agents/skills/import-context/SKILL.md`
   - `.agents/skills/test-cases/SKILL.md`
   - `.agents/commands/` (para los comandos markdown de Claude Code)
   - `.agents/00-index.md`

2. Copia los prompts en formato YAML desde `shared/prompts/fixes/` en la raíz del repositorio a la ruta elegida de prompts compartidos en tu proyecto (ej: `.ia/shared/fixes/`):
   - `.ia/shared/fixes/generate-fix-prompt.yaml`
   - `.ia/shared/fixes/apply-fix-prompt.yaml`
   - `.ia/shared/fixes/import-context-prompt.yaml`
   - `.ia/shared/fixes/test-cases-prompt.yaml`
   - Copia también el contenido de `shared/templates/results/*` a `.ia/shared/fixes/templates/`.

3. Actualiza manualmente las referencias a las rutas de archivos dentro de los `SKILL.md` y de los archivos de comandos para que apunten a las ubicaciones reales de los archivos en tu proyecto.

---

## Estructura de Carpetas Generada

Una vez instalado en tu proyecto destino, la estructura de carpetas se verá así:

```text
mi-proyecto/
|-- .agents/                         <-- Carpeta del Agente (Opcional)
|   |-- 00-index.md                  <-- Índice maestro de referencia de skills
|   |-- commands/                    <-- Comandos nativos para Claude Code
|   |   |-- planning.md              <-- /planning
|   |   |-- apply-planning-task.md   <-- /apply-planning-task
|   |   |-- generate-fix.md
|   |   |-- apply-fix.md
|   |   |-- import-context.md
|   |   |-- test-cases.md
|   |   `-- import-prototype.md
|   `-- skills/                      <-- Adaptadores de Skill para Antigravity / Cursor
|       |-- planning/SKILL.md
|       |-- apply-planning-task/SKILL.md
|       |-- generate-fix/SKILL.md
|       |-- apply-fix/SKILL.md
|       |-- import-context/SKILL.md
|       |-- test-cases/SKILL.md
|       `-- import-prototype/SKILL.md
|
|-- .ia/                             <-- Carpeta unificada de IA y configuraciones
|   |-- mvp/                         <-- Construcción inicial del proyecto (MVP)
|   |   `-- tasks/                   <-- Tareas secuenciales de ingeniería
|   |       |-- 00-indice.md         <-- Índice maestro del MVP
|   |       |-- bitacora-ejecuciones.md <-- Log de tareas aplicadas
|   |       |-- pendientes/          <-- Tareas planificadas (TASK-01-..., TASK-02-...)
|   |       `-- aplicadas/           <-- Tareas implementadas y validadas
|   |
|   |-- shared/                      <-- Fuente de verdad compartida (solo lectura para ejecución)
|   |   `-- fixes/
|   |       |-- planning-prompt.yaml
|   |       |-- apply-planning-task-prompt.yaml
|   |       |-- generate-fix-prompt.yaml
|   |       |-- apply-fix-prompt.yaml
|   |       |-- security-checklist.md       <-- Checklist de seguridad por superficie (paso 5.1 de apply-fix)
|   |       |-- apply-implementation-release-prompt.yaml  <-- Secciones de release (7.1-7.3)
|   |       |-- import-context-prompt.yaml
|   |       |-- test-cases-prompt.yaml
|   |       |-- import-prototype-prompt.yaml
|   |       `-- templates/           <-- Plantillas que se copian a cada scope real
|   |           |-- mvp-task-template.yaml
|   |           |-- 00-indice-mvp.md
|   |           |-- ejecuciones-mvp.md
|   |           |-- ejecuciones.md
|   |           |-- ejecuciones.yaml
|   |           |-- impacto-documentacion-funcional.md
|   |           |-- impacto-documentacion-funcional.yaml
|   |           `-- casos-uso-testers.md
|   |
|   `-- results/                     <-- Carpeta de salida editable con el historial real del proyecto
|       |-- fixes/
|       |   |-- 00-indice.md         <-- Índice local de todos los fixes del proyecto
|       |   |-- import-report-*.yaml <-- Reportes de importaciones realizadas
|       |   `-- <scope>/             <-- Una subcarpeta por módulo afectado (ej: checkout, auth)
|       |       |-- ejecuciones.md   <-- Log local de ejecuciones de este modulo
|       |       |-- impacto-documentacion-funcional.md
|       |       `-- pending/         <-- Fixes diseñados pero pendientes de implementar
|       |           `-- FX-YYYYMMDD-HHMM-hash-slug.yaml
|       |       `-- implemented/     <-- Fixes aplicados con éxito en la base de código
|       |           `-- FX-YYYYMMDD-HHMM-hash-slug.yaml
|       `-- tests/                   <-- Resultados de pruebas y casos de uso
|           `-- <proyecto>/          <-- Una subcarpeta por proyecto/módulo
|               `-- casos-uso-testers.md <-- Relación de casos de uso para los testers
|
`-- packages/fixes/                  <-- Paquete del instalador
```

---

## Ciclo de Vida y Skills Disponibles

El flujo de trabajo cubre desde la concepción del MVP hasta el mantenimiento continuo mediante fixes técnicos:

```mermaid
graph TD
    DOC[Documentación del Proyecto docs/ o README.md] -->|/planning| PLAN[Generación de tareas MVP en .ia/mvp/tasks/pendientes/]
    PLAN -->|/apply-planning-task| CODE[Codificación y pruebas automáticas]
    CODE -->|Revisión de código y confirmación| APPLIED[Tareas aplicadas en .ia/mvp/tasks/aplicadas/]
    APPLIED -->|Contexto fundacional del proyecto| CTX[(Contexto Global para Fixes)]
    CTX -->|/generate-fix| FIX_PEND[Diseño de fix técnico en pending]
    FIX_PEND -->|/apply-fix| FIX_DONE[Fix implementado en base de código]
    CTX -->|/test-cases| TESTS[Casos de prueba para testers]
```

### 0. Planificación Inicial del MVP (`planning`)
Es uno de los primeros comandos a ejecutar en un proyecto nuevo. **Solo funciona si el proyecto ya está definido** en su documentación (por ejemplo, en `docs/`, `documentation/` o un `README.md` detallado).
- **Comando**: `/planning [ruta_documentación_opcional]`
- **Rol**: Asume el rol de un **equipo completo de ingeniería de desarrollo**:
  - **Lead Software Architect**: Estructura general, arquitectura de capas, modularidad y dependencias.
  - **Senior Backend & Frontend Engineers**: Modelado de contratos, interfaces, APIs, componentes y rutas.
  - **QA Engineer**: Criterios de aceptación, casos de prueba unitarios y de borde.
  - **DevOps / Security**: Variables de entorno, scripts de validación, build y reglas de seguridad.
- **Acción**: Lee la documentación, delimita el alcance del MVP y genera tareas atómicas estandarizadas en YAML bajo `.ia/mvp/tasks/pendientes/` con nombres ordenados (`TASK-01-...`, `TASK-02-...`), junto al índice maestro `.ia/mvp/tasks/00-indice.md` y su bitácora.

### 0.1. Construcción y Aplicación de Tareas MVP (`apply-planning-task`)
Permite construir el proyecto paso a paso de forma secuencial y bajo supervisión humana:
- **Comando**: `/apply-planning-task [task_id_opcional]`
- **Acción**: 
  1. Detecta automáticamente la siguiente tarea en orden de ejecución (`execution_order` más bajo) en `.ia/mvp/tasks/pendientes/`.
  2. Implementa el código necesario respetando estrictamente `scope.affected_paths`.
  3. Crea o actualiza las pruebas unitarias para todo archivo modificado y verifica que pasen al 100%.
  4. Ejecuta las validaciones automáticas.
  5. **Revisión del desarrollador**: Se detiene y presenta al desarrollador un panel con los archivos modificados, resultados de pruebas y chequeos manuales. Tu tarea como desarrollador es **revisar el código y confirmar los cambios**.
  6. Tras tu confirmación, actualiza el registro (`implementation_record`), mueve la tarea a `.ia/mvp/tasks/aplicadas/`, actualiza el índice y la bitácora, y anuncia cuál es la siguiente tarea en cola.
  7. **Suma al Contexto Global**: Todas las tareas aplicadas quedan archivadas en `.ia/mvp/tasks/aplicadas/`, sirviendo de contexto fundacional para los comandos de fixes técnicos posteriores.

### 1. Importar Contexto Histórico (`import-context`)
Cuando tienes fixes antiguos documentados en texto libre (Markdown o formatos YAML antiguos) y quieres integrarlos en el historial estructurado de este proyecto:
- **Comando**: `/import-context <ruta_directorio_antiguo>`
- **Acción**: La IA leerá los archivos de la ruta especificada de forma inteligente, extraerá su contenido (título, descripción, archivos afectados, etc.), los estructurará bajo el nuevo formato YAML y los ubicará en la carpeta del proyecto correspondiente en estado `implemented`. Finalmente, generará un reporte de importación y eliminará la carpeta temporal de origen para evitar re-importaciones redundantes.

### 2. Diseño de la Solución Técnica (`generate-fix`)
Cuando se reporta un nuevo problema o requerimiento técnico:
- **Comando**: `/generate-fix <descripción del problema>`
- **Acción**: La IA deduce el módulo (scope) afectado en tu base de código aprovechando el contexto generado en las tareas del MVP, crea las carpetas de salida correspondientes en `.ia/results/fixes/<scope>/` si no existen (copiando las plantillas de `ejecuciones.md` e `impacto-documentacion-funcional.md`), genera un identificador único secuencial y un hash aleatorio, escribe un borrador estructurado en YAML bajo `.ia/results/fixes/<scope>/pending/` detallando el plan sugerido, las restricciones de seguridad y el plan de pruebas, e inserta la fila correspondiente en el índice maestro `00-indice.md`.

### 3. Programación y Validación (`apply-fix`)
Cuando el desarrollador da luz verde para codificar la solución:
- **Comando**: `/apply-fix <hash_o_ID_del_fix>`
- **Acción**: La IA lee el archivo YAML correspondiente bajo `pending/`, revisa los archivos que tiene permitido modificar (`scope.affected_paths`), escribe los cambios de código correspondientes en tu editor, ejecuta las pruebas y comandos de compilación indicados en `validation.commands`, actualiza el estado del YAML a `"implemented"` llenando los campos de la rama, commit y metadatos de validación, mueve el archivo YAML a `implemented/`, actualiza el índice `00-indice.md` y registra la ejecución en la bitácora local del módulo.

### 4. Casos de Uso para Testers (`test-cases`)
Cuando se necesita extraer u obtener los casos de uso para verificar la calidad de un módulo/proyecto específico:
- **Comando**: `/test-cases <nombre_del_proyecto>`
- **Acción**: La IA localiza el proyecto indicado (usando `fixes-config.yaml` o buscando carpetas), analiza su estructura y código fuente (vistas, controladores, endpoints y archivos de prueba), e identifica los casos de uso principales, flujos normales y escenarios de borde. Genera y guarda un reporte detallado en Markdown en `.ia/results/tests/<proyecto>/casos-uso-testers.md` y muestra los resultados estructurados en el chat.

### 6. Implementaciones de varios fixes
Cuando una funcionalidad completa requiere varios fixes (base de datos, backend, frontends, documentación), se agrupan en una **implementación**: una capa de control con nombre corto, rama propia y avance medible, que permite retomar el trabajo en cualquier momento.

- **`/generate-implementation [nombre-corto] <descripción> [adoptar: hash1 hash2]`**: propone o valida el nombre (kebab-case, 2 a 4 palabras, máx. 30 caracteres, p. ej. `renta-departamentos`), planifica los fixes ordenados por dependencias, presenta el plan para confirmación, los genera con `generate-fix` (o adopta los existentes) y crea el manifiesto `.ia/results/implementations/<nombre>/implementation.yaml`. No crea ramas ni commits.
- **`/apply-implementation [nombre] [one|release|notify|redeploy|control-local]`**: si la rama `feature/<nombre>` no existe, la crea desde la rama base; si no es la rama actual, se cambia sola (se detiene si hay cambios sin commit). Aplica los fixes pendientes en orden con `apply-fix`, hace un commit por fix (`Implementation: <nombre>` / `Fix: <fix_id>` en el cuerpo) y sube la rama. Se detiene en pasos manuales (credenciales, proveedores, tiendas) hasta que el desarrollador confirma. Incorpora al plan los fixes derivados que genere `apply-fix` (p. ej. alineación de documentación). Al completar todo y con confirmación explícita: integra `feature/<nombre>` → rama base → rama de producción (solo fast-forward), sube y despliega según `implementations.release` de `fixes-config.yaml` (`ci`, `command` o `none`). Si el despliegue termina bien y `implementations.release.notify.enabled` es true, genera `.ia/results/implementations/<nombre>/casos-uso-testers.md` (casos de uso a revisar, en lenguaje funcional) y lo envía por correo al equipo de pruebas con `send-release-report` (SMTP, credenciales desde `env_file`/variables `<smtp_prefix>HOST|PORT|USER|PASS`). `/apply-implementation <nombre> notify` reenvía el correo de una implementación ya liberada. Si el código quedó integrado pero el despliegue falló (`ready_to_release` con `release.executed` fallido), `/apply-implementation <nombre> redeploy` diagnostica la ejecución fallida con salidas filtradas, aplica la corrección mínima en `hotfix/<nombre>-deploy` desde la rama base, valida, pide confirmación (causa, archivos y `git diff --stat`) y solo entonces integra a la rama base y a producción, sigue el despliegue y, si queda bien, completa el cierre (`released`, correo y commit). Nunca debilita controles (no desactiva `npm audit`, no baja `--audit-level`, no salta pruebas); si la única salida es aceptar un riesgo, devuelve la pregunta al desarrollador.
- **`/show-implementations [all|nombre]`**: lista las implementaciones con estado, avance (`5/10 (50 %)`), rama, siguiente fix y bloqueos, o el detalle de una. Solo lectura.

Configuración en `fixes-config.yaml` (ver `fixes-config.yaml.example`): `implementations.base_branch`, `production_branch`, `branch_prefix`, `max_fixes_per_session`, `session_budget_points`, `workload_points`, `subagent_model`, `subagent_batch_points`, `subagent_batch_max_fixes` y `release` (modo y comandos de despliegue por scope).

**Control del contexto y del consumo de tokens**: cada fix lleva una carga estimada (`workload`): S = 1, M = 2, L = 3 o XL = 5 puntos, +1 si deja una decisión abierta. La estima `generate-fix` y la copia al manifiesto `generate-implementation`, que también divide los XL. Cada sesión de `/apply-implementation` aplica fixes en orden mientras la suma de puntos quepa en `session_budget_points` y sin pasar de `max_fixes_per_session` (tope duro). Después pide continuar en un chat nuevo o tras `/clear`; el manifiesto permite retomar sin perder nada. Sin `session_budget_points` el comportamiento es el anterior: solo el tope de fixes, 2 por defecto. En agentes con subagentes (Claude Code), cada fix se aplica en un subagente nuevo y la conversación principal solo conserva su resumen, unos pocos miles de tokens por fix. Por eso el gasto de una sesión lo determinan los puntos, no el número de fixes. Cuando la plataforma informa el consumo del subagente, se guarda en `workload.actual` para recalibrar la escala. Como referencia, en un proyecto real (migración + prueba SQL + suite en stack local) un fix M consumió ~100 k tokens de subagente y una ronda de decisión ~50 k. Los logs se consultan siempre filtrados.

**Arranque del subagente, lotes y paquete de contexto**: con 142 fixes medidos, el costo de un subagente lo domina su arranque (reglas del proyecto, prompts y descubrimiento del código): la mediana fue ~124 k tokens para S, ~161 k para M y ~192 k para L, mientras que continuar un subagente ya cargado costó ~15 k por fix. Por eso `/apply-implementation` aplica en lote, en el mismo subagente, los fixes S/M consecutivos del mismo scope (hasta `subagent_batch_points`, default 4, y `subagent_batch_max_fixes`, default 3), cada uno con su propio commit; y cada implementación tiene un `context-pack.md` (máx. ~150 líneas: decisiones, rutas, contratos, validación y lo ya hecho) que los subagentes leen en vez de redescubrir el contexto. Los valores recomendados de sesión son `session_budget_points: 12` y `max_fixes_per_session: 6`.

### 7. Comunicación remota vía Telegram (`/config-telegram` y `telegram-bridge`)
Cuando no estás frente a la computadora, puedes recibir notificaciones cuando se agote el presupuesto de la sesión (`session_budget_points` / `max_fixes_per_session`), responder decisiones que detienen un fix (`necesita_decision`, pasos manuales `before_fix`) con botones o texto libre y aprobar nuevas sesiones limpias desde el celular.

1. **Configuración guiada (recomendado):** ejecuta **`/config-telegram`** dentro de tu agente (o `./telegram-bridge configure --discover --send-test` en terminal). Te pedirá el token de `@BotFather`, detectará tu `chat_id` automáticamente, guardará las credenciales en `.env.telegram` (permisos `0600`, agregado a `.gitignore`), configurará `implementations.remote` en `fixes-config.yaml` y enviará un mensaje de prueba.
2. **Escucha automática en segundo plano (sin activación manual, multi-proyecto):** al correr `/apply-implementation <nombre>` con `remote.enabled: true` y `auto_start_daemon: true` (activo por defecto), el flujo levanta automáticamente (o reutiliza si ya existe) un **daemon compartido por token de bot** en `~/.workflow-agents/telegram-daemons/<hash>/` (con `caffeinate -i` en macOS).
   - Si corres 2 o más proyectos en paralelo usando el mismo bot, comparten un **único** proceso en escucha (cero conflictos `HTTP 409`). Cada mensaje lleva el prefijo `[proyecto · implementación]`, los botones enrutan al proyecto exacto y, si hay varias preguntas abiertas a la vez, basta hacer **Reply** al mensaje que quieres contestar.
   - Atiende `/help`, `/projects`, `/status` (resumen consolidado de todos los proyectos activos), `/info`, `/pending`, `/answer`, `/new`, `/run`, `/done`, `/kill`, `/take`, `/local`, `/release`, `/redeploy`, `/cancel`, `/exec`, `/execs`, `/exec_stop`, `/pause [proyecto]`, `/resume [proyecto]`, `/restart` y `/stop`, además de botones `[▶ Iniciar siguiente sesión]` cuando se agota el presupuesto (si configuraste `agent_command`). Ver el punto 5.
   - Se detiene solo cuando todas las implementaciones registradas terminan (`released` o `canceled`) y ningún proyecto conocido tiene `allow_remote_create: true`, o manualmente con `./telegram-bridge daemon stop`.
   - Por seguridad, `allow_remote_release` viene en `false` por defecto (si se activa, exige escribir literalmente `LIBERAR <nombre>`).
   - **Despliegue fallido tras integrar:** el aviso llega con `[🛠 Corregir y relanzar]` y `[⏸ Lo reviso en la compu]`. Con `allow_remote_release: true`, el botón lanza `/apply-implementation <nombre> redeploy` (una sola corrección a la vez por implementación, hasta `max_redeploy_attempts`, default 2) y el agente vuelve a pedir confirmación por Telegram antes de subir la corrección; con `false`, responde que se haga desde la compu con ese mismo comando.
3. **Crear y lanzar implementaciones desde Telegram (1.7.0):**
   - **Descubrimiento de proyectos:** el daemon conoce los proyectos de la máquina con `implementations.remote.enabled: true` y el mismo bot, aunque no tengan implementación activa: los registrados en `known_projects.json` (se alimenta en `telegram-bridge daemon start`, `configure` y `session start`) y los de `~/.workflow-agents/installations.json` (comparando la huella del token de su `env_file`). Desde Telegram solo se acepta el **nombre** de la carpeta del proyecto, nunca una ruta.
   - `/help [proyecto]`: comandos con su sintaxis y **sugerencias de próximas ejecuciones** calculadas del estado real (decisiones pendientes y releases primero; `/run` con botón para las acciones seguras; `LIBERAR` nunca lleva botón). El menú del bot se registra con `setMyCommands` al arrancar el daemon y en `configure`.
   - `/projects`: proyectos conocidos, si permiten creación remota, sesiones en curso e implementaciones activas con su canal de control.
   - `/new <proyecto> <nombre-corto> <descripción…>`: valida el slug (`^[a-z0-9][a-z0-9-]{1,48}$`), que no exista la implementación ni la rama, la descripción (1–2000 caracteres), `allow_remote_create: true` (default `false`, fail-closed), que el proyecto esté en su rama base, el árbol sin cambios versionados y que no haya otra sesión en ese proyecto. Lanza `generate_command` (default derivado de `agent_command`: `/generate-implementation {name} remote-request:{request_file}`) sin shell; la descripción viaja en un JSON `0600` dentro del runtime dir (`create-requests/`), también expuesto en `WORKFLOW_AGENTS_REQUEST_FILE`. El agente pregunta por Telegram (`ask` con `pause`), hace el commit del plan y envía el resumen con `[▶ Iniciar implementación]` / `[⏸ Dejar planificada]`.
   - `/run <proyecto> <nombre>`: lanza `/apply-implementation <nombre>` si está `planned`, `in_progress` o `blocked`, con control remoto, árbol limpio (se ignora el manifiesto propio) y sin otra sesión viva en el proyecto; la registra en `projects.json` para presupuesto, decisiones, redeploy y `LIBERAR`.
   - Un solo agente por árbol de trabajo: cada lanzamiento deja un marcador con pid en `sessions/` del runtime dir (las sesiones locales usan `telegram-bridge session start|stop` con heartbeat). Cada lanzamiento queda en `daemon.log`.
   - Para recibir `/new` sin implementaciones en curso, deja el daemon escuchando con `telegram-bridge daemon start` (sin nombre) dentro de un proyecto habilitado; mientras alguno tenga `allow_remote_create: true` no se cierra al terminar las implementaciones (solo por `--idle-timeout`, default 24 h; `0` = indefinido).
4. **Canal de control (`control: remote | local`):** si se inicia en Telegram, se administra en Telegram; si se inicia en la compu, en la compu. Las sesiones lanzadas por el daemon reciben `WORKFLOW_AGENTS_CHANNEL=telegram`; sin esa variable la sesión es local. El manifiesto guarda `control`, `control_since` y `control_by`. Con `local` no se usan `ask`, avisos ni botones, y el daemon rechaza `/run`, botones, `LIBERAR` y redeploy explicando cómo transferirla. Transferencias explícitas: `/take <proyecto> <nombre>` en Telegram (si no hay sesión local viva; hace commit solo del manifiesto) y `/apply-implementation <nombre> control-local` en la compu; una sesión local sobre una implementación remota pregunta antes de tomarla. Manifiestos sin `control` (anteriores a 1.7.0): `remote` si tienen entrada en `projects.json` del daemon, si no `local`.
   - **Espejo local (1.8.0):** con `control: local` las acciones (lanzar sesiones, liberar, corregir despliegues) siguen en la compu, pero con `remote.local_mirror: true` (default) cada **pregunta** de la sesión local se hace a la vez en el chat y en Telegram (`ask --mirror-local --req-id <id>` en segundo plano). Gana la primera respuesta: si respondes en Telegram, la sesión local continúa con esa respuesta; si respondes en el chat, el agente ejecuta `telegram-bridge request resolve <id> --answer "…"` y los botones en Telegram se retiran ("Respondida en la compu"). Los avisos (presupuesto, bloqueo, listo para release, despliegue fallido) también llegan a Telegram; el de presupuesto agotado trae `[📲 Pasar a Telegram y continuar]` (hace `/take` + `/run`) y `[🖥 Sigo en la compu]`. Con `local_mirror: false` la sesión local solo usa el chat.
5. **Administración completa desde Telegram (1.8.0):** lo que se administra en Telegram se administra entero desde allí:
   - `/info <proyecto> <nombre>`: estado, avance, canal, rama, sesión en curso, decisión pendiente, fixes con su estado, pasos manuales (con sus ids), último release y últimos eventos del log.
   - `/pending`: reenvía las preguntas abiertas (de sesiones remotas y de la compu) para responderlas con botón o Reply, y lista las decisiones guardadas en manifiestos sin sesión esperando.
   - `/answer <proyecto> <nombre> <respuesta…>`: responde la pregunta abierta de esa implementación o, si ninguna sesión espera, guarda la respuesta en `pending_decision` (`resolved`) y, con control remoto, relanza la sesión (`/run`).
   - `/done <proyecto> <nombre> <paso> [notas]`: marca un paso manual `done` (evento `manual_step_done`, commit solo del manifiesto).
   - `/kill <proyecto> <nombre>`: detiene la sesión que lanzó el daemon (nunca una de la compu) y pausa relanzamientos; llega el aviso "Sesión interrumpida" con la opción de guardar lo hecho en un stash y relanzar.
   - `/local <proyecto> <nombre>`: devuelve el control a la compu (commit solo del manifiesto); sus preguntas siguen llegando a Telegram por el espejo local.
   - `/release <proyecto> <nombre>`: valida estado, canal y `allow_remote_release` y pide `LIBERAR <nombre>`. `LIBERAR` también funciona si la implementación remota no estaba registrada en la escucha, y se rechaza si hay una sesión corriendo en el proyecto.
   - `/redeploy <proyecto> <nombre>`: igual que el botón `[🛠 Corregir y relanzar]`, con los mismos topes.
   - `/cancel <proyecto> <nombre>`: pide escribir `CANCELAR <nombre>` en 5 minutos y deja la implementación `canceled` (no borra ramas ni código; commit solo del manifiesto).
   - `/done`, `/answer` sin pregunta abierta, `/local` y `/cancel` no tocan el manifiesto si hay una sesión viva de esa implementación.
6. **Petición libre para destrabar situaciones (1.9.0):**
   - `/exec [proyecto] <petición…>` (alias `/libre`): lanza el agente del proyecto con tu texto tal cual (`claude -p "<preámbulo + petición>"`, derivado de `agent_command` reemplazando el argumento de `-p`, o `exec_command` con `{prompt}`), en el directorio del proyecto, y al terminar te envía su resumen final (últimos 3000 caracteres de la salida). El proyecto se puede omitir si solo uno tiene la ejecución libre activada.
   - `/execs` lista las peticiones en curso y las 5 últimas; `/exec_stop [id]` detiene una (SIGTERM al grupo y SIGKILL a los 20 s) y envía su salida parcial.
   - Seguridad: fail-closed con `implementations.remote.allow_remote_exec: true` por proyecto (default `false`); solo el chat autorizado; sin shell (la petición es un argumento; `$(…)` y comillas llegan literales); tope `exec_timeout_min` (default 60, máx. 720); máximo 2 en paralelo; salida y metadatos en `exec/` del runtime dir con permisos `0600`, retenidos 7 días. Si hay otra sesión en el mismo proyecto se lanza igual y se avisa (comparten el árbol de trabajo).
7. **Supervisor de la escucha (1.9.0):** `telegram-bridge supervise install` (dentro de un proyecto habilitado) instala el LaunchAgent `com.workflow-agents.telegram-daemon` (macOS, `launchd`), que cada 60 s ejecuta `supervise tick`: si la escucha no está corriendo la relanza, y si su latido (`heartbeat` del runtime dir, se actualiza en cada vuelta del bucle) lleva más de 5 min sin actualizarse la considera colgada, la detiene y la relanza. Si fue una caída inesperada o un cuelgue, avisa por Telegram. Bitácora en `~/.workflow-agents/telegram-supervisor.log`.
   - `/restart` en Telegram reinicia la escucha (el supervisor la relanza en ≤ 1 min); `/stop` la detiene y deja el supervisor en pausa hasta un `telegram-bridge daemon start` en la compu.
   - `supervise status` muestra si está instalado/cargado, si está en pausa, el pid y la edad del latido; `supervise uninstall` lo retira.

### 8. Registro de instalaciones y avisos de nuevas versiones (`releases.json`, `check-updates`, `notify-release`)
- **Versionado estructurado:** `releases.json` y `CHANGELOG.md` documentan la versión actual y las novedades de cada entrega.
- **Registro automático al instalar (`packages/fixes/install.js`):**
  - Guarda `.ia/shared/fixes/.installed-version.json` en cada proyecto destino.
  - Mantiene el registro local de proyectos en `~/.workflow-agents/installations.json` y el registro central de instaladores en `.workflow-agents-registry.json` (gitignored, configurable con `--registry` o `WORKFLOW_AGENTS_REGISTRY`, más webhook opcional `--webhook`).
  - Comandos útiles del instalador:
    ```bash
    node packages/fixes/install.js --check          # revisa si el proyecto actual tiene actualización
    node packages/fixes/install.js --list-installs  # lista proyectos/instaladores y su versión
    node packages/fixes/install.js --update-all     # muestra novedades y ofrece actualizar tus proyectos
    ```
- **Pull automático en los agentes (`/check-updates` y `check-updates`):** verifica si existe una versión nueva (local o en GitHub con caché de 24 h), muestra qué hay de nuevo y pregunta si deseas instalarla (`./check-updates --apply --git-pull`).
- **Push a instaladores registrados (`notify-release`):**
  ```bash
  ./notify-release list                                                     # quién instaló y quién está desactualizado
  ./notify-release sync-subscribers --tg-env-file .env.telegram             # registra quienes enviaron /subscribe al bot
  ./notify-release announce --tg-env-file .env.telegram --dry-run           # previsualiza avisos con changelog
  ./notify-release announce --tg-env-file .env.telegram --channel telegram  # envía aviso por Telegram (o email/both)
  ```



---

## Esquema YAML de los Fixes

Los archivos de fix generados por la herramienta se guardan en formato YAML y mantienen la compatibilidad con el esquema original del proyecto para garantizar soporte con herramientas previas. Ejemplo de estructura:

```yaml
fix_id: "FX-20260709-1300-a7f3c91b-evitar-doble-pago"
hash: "a7f3c91b"
status: "pending"
project:
  key: "checkout"
  type: "frontend"
  framework: "react"
title: "Evitar doble pago por doble click"
problem:
  description: "El botón de pagar realiza doble cobro si se presiona muy rápido"
  symptoms:
    - "Múltiples llamadas a Stripe onSubmit"
  expected_behavior: "Deshabilitar botón de pago en submit"
resolved_question:
  question: "¿Qué resolvimos en este fix?"
  answer: "Deshabilitar el botón de checkout en el estado de carga (isProcessing) para evitar peticiones redundantes."
scope:
  affected_paths:
    - "src/frontend/checkout/CheckoutButton.tsx"
  allowed_changes:
    - "Agregar estado isProcessing y propiedad disabled"
  out_of_scope:
    - "No modificar el CSS global ni el SDK de Stripe"
validation:
  commands:
    - "npm run test src/frontend/checkout/CheckoutButton.test.tsx"
  manual_checks:
    - "Hacer clics rápidos repetitivos en el botón de pago en la versión local"
implementation_record:
  implemented_at: null
  implemented_by: null
  git_branch: null
  commit_hash: null
  modified_files: []
  validations_run: []
  result: null
  notes: null
```

---

## Modelo de Seguridad

Este flujo de trabajo impone restricciones explícitas sobre las acciones de edición que el agente de IA puede realizar durante el comando `apply-fix`:
1. El archivo de fix define la lista blanca de archivos a cambiar en `scope.affected_paths`.
2. El agente de IA tiene la obligación por política de **modificar únicamente** esos archivos.
3. Si el agente requiere modificar archivos no listados o archivos en `scope.out_of_scope`, debe detenerse inmediatamente y notificar al desarrollador para actualizar el plan en el YAML antes de proceder.

Esto limita drásticamente el "radio de explosión" o posibilidad de regresiones accidentales en archivos no relacionados durante la codificación automática por IA.

### Criterio permanente: seguridad primero

Todos los prompts (`generate-fix`, `apply-fix`, `generate-implementation`, `apply-implementation`, `apply-planning-task`) aplican un criterio fijo, no configurable:

- Ante cualquier decisión abierta, `[PENDIENTE]`, ambigüedad o hallazgo de seguridad se elige la opción más segura (autorización en servidor, mínimo privilegio, fail-closed, sin exponer datos de más).
- La funcionalidad documentada se conserva: si cerrar un hueco rompe un flujo, se corrige el flujo en el mismo fix o en uno derivado; nunca se deja el hueco abierto.
- Los hallazgos de cualquier severidad se corrigen o se derivan a un fix; `aceptado_por_desarrollador` exige decisión explícita del desarrollador.
- No se consulta al desarrollador solo para elegir entre opción segura y permisiva; `apply-implementation` decide la opción segura, la registra en `decisions` del manifiesto y la informa. Sí consulta cuando la opción segura rompería funcionalidad sin alternativa, ante pasos manuales y antes de publicar hacia afuera.

---

## Licencia y Propiedad

© [Master Tech Team](https://mastertechteam.com). Todos los derechos reservados salvo que se indique lo contrario en un archivo `LICENSE` de este repositorio.

## Importar prototipos en React y React Native

El instalador incluye `import-prototype`, con el mismo formato portable de las demás herramientas: prompt YAML compartido en `.ia/shared/fixes/`, adaptador `SKILL.md` y comando `/import-prototype`. Cualquier agente capaz de leer instrucciones y editar el proyecto puede seguir el prompt directamente; el reconocimiento automático de skills y comandos depende de la herramienta.

Sus reglas están incorporadas en el prompt y no requieren acceder a Consulta. Reproduce fielmente la interfaz recibida y sigue el orden **reutilizar → adaptar → crear lo que falta**, respetando las carpetas del destino. Solo implementa React o React Native; la capa Tauri queda fuera del alcance. Mantiene servicios reales existentes y distingue datos de demostración cuando faltan conexiones.

Ejemplo de solicitud:

```text
Usa import-prototype.
Origen: <carpeta, código, capturas o mensaje de importación con enlace>
Destino: <ruta de la aplicación>
Plataforma: <web | desktop | mobile>
Alcance: <pantallas o flujos solicitados>
```

Los enlaces privados requieren acceso autenticado mediante herramientas disponibles o una exportación local. La skill no instala ni autentica conectores. Para agregarla a una instalación previa, vuelve a ejecutar `packages/fixes/install.js` desde el proyecto destino con las mismas carpetas de agente e IA. El instalador actualiza los prompts, adaptadores y comandos generados.

La skill distingue **web**, **desktop** y **móvil** antes de editar. En solicitudes mixtas asigna cada grupo de pantallas a su aplicación y raíz de UI; también distingue entre varias aplicaciones web. Puedes indicar, por ejemplo, `portal → web → source/customer`, `consola → desktop → source/app` y `móvil → mobile → source/movil`. Estas asignaciones son ejemplos, no se deducen automáticamente del nombre. En desktop solo modifica el frontend React y preserva la capa Tauri.

### Destino y alcance

**Destino es la raíz de la aplicación.** La skill descubre dentro la raíz del paquete frontend y la ubicación real del código. También acepta una ruta directa al frontend. No agrega carpetas src ni reconstruye una aplicación existente.

| Plataforma | Destino de ejemplo | Ubicación del código UI en Consulta |
|---|---|---|
| web | source/customer | source/customer/src |
| web | source/landing | source/landing/src |
| web | source/superadmin | source/superadmin/src |
| desktop | source/app | source/app/src, con App.tsx y main.tsx |
| mobile | source/movil | source/movil, según su entrada App.js |

Son ejemplos: siempre se verifica la estructura existente. En desktop, source/app/src y source/app/src-tauri son partes del mismo proyecto; esta skill trabaja solo en el frontend React. Conserva TypeScript o JavaScript y las dependencias del destino.

Para implementar toda la interfaz desktop:

```text
Usa import-prototype.
Origen: <enlace, carpeta o mensaje completo del prototipo>
Plataforma: desktop
Destino: source/app
Alcance: todo
```

**Todo** incluye las pantallas, estados, navegación, interacciones y recursos disponibles del prototipo para esa aplicación y plataforma. No incluye otras aplicaciones, backend ni cambios a Tauri. Si solo quieres una parte, usa por ejemplo `Alcance: pacientes y consultas`. Si omites el alcance, se usa tu selección explícita; si tampoco hay selección, se cubre la interfaz disponible de la app elegida. Se aclaran destinos ambiguos antes de implementar esas partes.

Para varias aplicaciones, indica cada asignación en una misma solicitud:

```text
Usa import-prototype.
Origen: <prototipo con varias aplicaciones>
- Consola: plataforma desktop; destino source/app; alcance todo.
- Portal: plataforma web; destino source/customer; alcance todo.
- Móvil: plataforma mobile; destino source/movil; alcance todo.
```

La skill reutiliza primero las pantallas, componentes, estilos y conexiones de cada app. Respeta el sistema visual instalado, incluido Bantis cuando exista; no confunde los recursos del generador con componentes ya instalados ni ejecuta generadores que alteren Tauri. La fidelidad visual se comprueba con las herramientas disponibles y se informan las limitaciones de validación.

### Actualizar una instalación existente

Desde la raíz de tu proyecto destino (por ejemplo Consulta), ejecuta:

```powershell
node C:\Users\Ivan\Documents\Proyectos\GitHub\workflow-agents\packages\fixes\install.js .agents .ia
# Si también utilizas Claude Code:
node C:\Users\Ivan\Documents\Proyectos\GitHub\workflow-agents\packages\fixes\install.js .claude .ia
```

El instalador sobrescribe los prompts, plantillas, adaptadores, comandos e índice generados con la versión de workflow-agents, incluidas modificaciones locales a esos archivos. Conserva los resultados existentes en .ia/results y no modifica el código de tus aplicaciones. Instalar no importa el prototipo: después debes invocar la skill con origen, destino y alcance.
