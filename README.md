# fixes-agent

**Un flujo de trabajo de fixes técnicos, portátil y agnóstico al agente de IA.**

Genera y ejecuta correcciones/refactors versionados usando un formato estructurado (YAML, con soporte de lectura para Markdown legado), sin atar tu equipo a un único proveedor de IA. Funciona igual de bien con Claude Code, Gemini/Antigravity CLI, o cualquier otro agente capaz de correr comandos de shell y leer su salida.

Mantenido por **[Master Tech Team](https://mastertechteam.com)**.

---

## Índice

- [¿Qué es esto?](#qué-es-esto)
- [¿Por qué "agente-agnóstico"?](#por-qué-agente-agnóstico)
- [Instalación](#instalación)
- [Configuración (`fixes-config.yaml`)](#configuración-fixes-configyaml)
- [Estructura de carpetas de fixes](#estructura-de-carpetas-de-fixes)
- [Comandos disponibles](#comandos-disponibles)
  - [`generate-fix`](#1-generate-fix)
  - [`apply-fix`](#2-apply-fix)
  - [`import-context`](#3-import-context)
- [Formatos de fix soportados](#formatos-de-fix-soportados)
- [Modelo de seguridad](#modelo-de-seguridad)
- [Preguntas frecuentes](#preguntas-frecuentes)
- [Contribuir](#contribuir)
- [Licencia y propiedad](#licencia-y-propiedad)

---

## ¿Qué es esto?

`fixes-agent` es un conjunto pequeño y portátil de scripts en Python (sin dependencias pesadas) que estandariza cómo un equipo crea, documenta, versiona y ejecuta fixes técnicos (bugs, refactors, deuda técnica) usando agentes de IA como Claude Code o Gemini.

En vez de pedirle a un agente "arregla X" en texto libre y perder el contexto de por qué y cómo se resolvió, `fixes-agent` te da:

- **Un formato estructurado** (YAML) para describir el problema, el plan de implementación, los archivos que se pueden tocar y el plan de verificación.
- **Versionado automático**: si un problema está relacionado con un fix anterior, se crea como sub-versión (`fx-a1b2c3.1-...`) en vez de perder la trazabilidad.
- **Un índice centralizado** (`00-indice.md`) con el historial de todos los fixes del repositorio, pendientes e implementados.
- **Delimitación de archivos** (`can_modify` / `cannot_modify`) para acotar el alcance de lo que un agente puede tocar al ejecutar un fix.
- **Tres comandos**: `generate-fix` (redactar el fix), `apply-fix` (implementarlo) e `import-context` (migrar fixes de una versión/repo anterior).

Se instala copiando una carpeta (`tools/fixes-agent/`) dentro de cualquier proyecto — no requiere un backend, una base de datos, ni una cuenta en un servicio externo.

---

## ¿Por qué "agente-agnóstico"?

La primera versión de esta herramienta delegaba todo el trabajo pesado (redactar el YAML, implementar el fix) a un agente autónomo de **Gemini vía el SDK de Antigravity**, incluso cuando quien invocaba el comando ya era otro agente de IA (por ejemplo, Claude Code) con su propio contexto de la conversación. Eso significaba:

- Depender de una `GEMINI_API_KEY` **siempre**, sin importar qué agente estuvieras usando.
- Pagar/gestionar dos modelos por cada fix: el que atendía tu conversación y el que la herramienta invocaba por su cuenta.
- No poder usar la herramienta con Claude Code, Cursor, Codex, o cualquier otro asistente sin configurar Gemini de todos modos.

Por eso, por defecto, **estos scripts usan el motor `native`**: no llaman a ningún modelo. Hacen únicamente el trabajo mecánico y determinista (buscar fixes relacionados, calcular claves de versión, leer/escribir el índice, validar restricciones de archivos) e imprimen un **brief** en la terminal. El agente que te está atendiendo en ese momento —el que ya tiene el contexto completo de la conversación— es quien lee ese brief y hace el trabajo de redacción/implementación con sus propias herramientas.

Gemini/Antigravity sigue disponible como **motor opcional** (`--engine gemini`) para los casos donde de verdad quieras ejecución desatendida, sin ningún agente conversacional al mando (por ejemplo, un cron job o una automatización headless).

```
                     ┌────────────────────────────┐
                     │   Tu agente conversacional  │
                     │ (Claude Code, Gemini, etc.) │
                     └──────────────┬─────────────┘
                                    │ ejecuta
                                    ▼
                     ┌────────────────────────────┐
        motor        │   generate-fix / apply-fix │      motor
       `native`  ◄───┤       (este repo)          ├───►  `gemini`
     (default)       └──────────────┬─────────────┘   (opcional,
                                    │ imprime brief         desatendido)
                                    ▼
                     El agente conversacional lee el
                     brief y hace el trabajo real con
                     sus propias herramientas.
```

---

## Instalación

`fixes-agent` se instala **dentro de cada proyecto** que lo va a usar (no es un paquete global). Los pasos son los mismos sin importar el proyecto:

### 1. Copia la herramienta

```bash
git clone https://github.com/master-tech-team/workflow-agents.git tools/fixes-agent
rm -rf tools/fixes-agent/.git   # vendoriza: lo dejas como archivos normales de tu repo
```

> Alternativa: usarlo como submódulo git si prefieres poder actualizarlo con `git submodule update`. La mayoría de los equipos prefieren vendorizarlo (sin `.git` propio) para poder aplicarle parches locales sin conflictos.

### 2. Dependencias de Python

El motor `native` (el que se usa por defecto) solo necesita:

```bash
pip3 install pyyaml pydantic python-dotenv
```

**Opcional — motor `gemini`.** Solo si vas a usar `--engine gemini` (ejecución desatendida sin agente conversacional al mando):

```bash
pip3 install google-antigravity
export GEMINI_API_KEY="tu_clave_aqui"   # o en un archivo .env en la raíz de tu proyecto
```

Consigue la clave en [Google AI Studio](https://aistudio.google.com/app/api-keys).

### 3. Configura tu proyecto

Crea `fixes-config.yaml` en la raíz de tu proyecto (usa [`fixes-config.yaml.example`](./fixes-config.yaml.example) como plantilla). Ver la sección [Configuración](#configuración-fixes-configyaml) abajo.

### 4. Registra los comandos en tu agente de IA

Elige según el agente que uses (puedes registrar varios a la vez si tu equipo usa distintas herramientas):

<details>
<summary><strong>Claude Code</strong> — slash commands nativos (recomendado)</summary>

```bash
mkdir -p .claude/commands
cp -r tools/fixes-agent/commands/* .claude/commands/
```

Esto registra `/generate-fix`, `/apply-fix` e `/import-context` en el menú de comandos de Claude Code. Alternativa sin copiar archivos: pega las instrucciones de [`CLAUDE.md.example`](./CLAUDE.md.example) en el `CLAUDE.md` de tu proyecto.
</details>

<details>
<summary><strong>Gemini / Antigravity</strong></summary>

```bash
mkdir -p .agents
cp -r tools/fixes-agent/skills .agents/
cp tools/fixes-agent/AGENTS.md.example .agents/AGENTS.md
```

Ajusta `.agents/AGENTS.md` si tu integración de Antigravity necesita algo adicional.
</details>

<details>
<summary><strong>Otro agente (Cursor, Codex, un script propio, etc.)</strong></summary>

El motor `native` solo necesita que tu agente pueda: (1) ejecutar un comando de shell, (2) leer su salida por stdout. Si tu herramienta soporta algún tipo de comando/skill/macro personalizado, dale instrucciones equivalentes a las de `CLAUDE.md.example` o `AGENTS.md.example` — la lógica es la misma independientemente del proveedor.
</details>

---

## Configuración (`fixes-config.yaml`)

Vive en la raíz de tu proyecto (no en este repo — es específico de cada proyecto que instale la herramienta):

```yaml
# Directorio donde se guardan los fixes y el índice 00-indice.md
fixes_dir: "fixes"

# Proyectos o componentes activos en tu repositorio.
# En un monorepo, una entrada por app/paquete. En un repo simple, una o dos.
projects:
  - name: "frontend"
    path: "src/frontend"
  - name: "backend"
    path: "src/backend"
```

---

## Estructura de carpetas de fixes

```
<raíz-del-proyecto>/
  fixes-config.yaml              # Configuración local del repositorio
  fixes/                         # fixes_dir (el nombre es configurable)
    00-indice.md                 # Índice unificado de todos los fixes
    global/                      # Contexto global / multi-componente
      00-indice.md
      10-auth-vulnerabilidad.yaml
    frontend/                    # Carpeta específica de un proyecto/componente
      fx-a1b2c3-loader-race.yaml
      fx-a1b2c3.1-loader-race-edge-case.yaml
```

---

## Comandos disponibles

### 1. `generate-fix`

Analiza el índice de fixes existente y prepara el terreno para redactar uno nuevo.

```bash
# Interactivo (pregunta proyecto y descripción)
./tools/fixes-agent/generate-fix

# Vía CLI
./tools/fixes-agent/generate-fix --project backend --problem "Optimizar consultas SQL en el endpoint de transacciones para evitar N+1"
```

**Motor `native` (default):** imprime un brief con el índice actual, los fixes existentes, una clave (hash) propuesta y el esquema YAML requerido. El agente que te atiende decide si el problema está relacionado con un fix previo (y lo versiona como sub-fix, ej. `82.1-*` o `fx-a1b2c3.1-*`) o si necesita una clave nueva, y luego escribe el YAML y actualiza `00-indice.md` con sus propias herramientas.

**Motor `gemini` (opcional):** delega el análisis y la redacción completa a un agente autónomo de Antigravity, que escribe el archivo sin intervención:

```bash
./tools/fixes-agent/generate-fix --project backend --problem "..." --engine gemini
```

---

### 2. `apply-fix`

Lee un fix existente e imprime todo lo necesario para implementarlo.

```bash
./tools/fixes-agent/apply-fix 82.1
./tools/fixes-agent/apply-fix fixes/frontend/82.1-loader.yaml
```

**Motor `native` (default):** imprime un brief de implementación (contexto, pasos mecánicos, plan de verificación, `can_modify`/`cannot_modify`). El agente que te atiende implementa el fix directamente con sus propias herramientas de edición — sin llamar a ningún modelo ni requerir API key. Cuando termine y verifique el cambio, marca el resultado:

```bash
./tools/fixes-agent/apply-fix 82.1 --mark-resolved   # o --mark-failed
```

Esto actualiza el `status` del YAML a `Resuelto`/`Fallido` y mueve la entrada a `## Implementados` en `00-indice.md`.

**Motor `gemini` (opcional):** arranca un agente autónomo de Antigravity que implementa el fix por su cuenta, respetando las mismas restricciones de archivos:

```bash
./tools/fixes-agent/apply-fix 82.1 --engine gemini
# --allow-commands si quieres que ejecute comandos de shell sin pedir confirmación
```

---

### 3. `import-context`

Migra fixes ya resueltos de una versión/repositorio anterior, para no perder el historial ni repetir soluciones ya conocidas.

Se ejecuta como un **Slash Command** interactivo en el chat del agente:

```text
/import-context /ruta/a/fixes-de-la-version-anterior
```

El agente de IA lee los archivos legados (YAML o Markdown) directamente y realiza la migración y el mapeo inteligente al nuevo formato YAML enriquecido utilizando sus capacidades de LLM (según las reglas de `.claude/commands/import-context.md` y `.agents/skills/import-context/SKILL.md`), actualizando `00-index.yaml` y eliminando la carpeta origen al finalizar.

---

## Formatos de fix soportados

- **`.yaml` / `.yml`** — formato nativo de esta herramienta. Ver el esquema completo impreso por `generate-fix` en modo `native`, o los ejemplos en `fixes/`.
- **`.md`** (lectura, best-effort) — si tu equipo ya documentaba fixes en Markdown antes de adoptar esta herramienta (título + metadata en bullets `**Campo:**` + secciones libres como "Problema", "Prompt para el agente", "Archivos modificados", "Validación", "Bitácora"), `apply-fix` puede encontrarlos y parsearlos igual que a un YAML, tolerando variaciones razonables de encabezado. `--mark-resolved`/`--mark-failed` actualiza el propio archivo `.md`, pero no reescribe índices con tablas complejas específicas de un proyecto — eso queda a cargo del agente.

---

## Modelo de seguridad

Cada fix declara explícitamente qué archivos puede tocar:

```yaml
meta:
  can_modify:
    - src/frontend/components/Loader.tsx
  cannot_modify:
    - src/frontend/components/LoaderLegacy.tsx
```

- **Motor `native`:** estas restricciones se comunican como instrucciones explícitas en el brief — el agente que implementa el fix debe respetarlas por diseño (no hay un sandbox técnico de por medio, así que el criterio del agente y las revisiones de código siguen siendo tu última línea de defensa).
- **Motor `gemini`:** el SDK de Antigravity impone estas restricciones a nivel de política — cualquier intento de escribir fuera de `can_modify` se bloquea antes de tocar disco.

En ambos casos, revisa el diff antes de mergear. Esta herramienta reduce el alcance de lo que un agente puede tocar; no reemplaza el code review.

---

## Preguntas frecuentes

**¿Necesito una cuenta de Google/Gemini para usar esto?**
No. El motor `native` (el que se usa por defecto) no llama a ningún modelo. Gemini solo es necesario si eliges explícitamente `--engine gemini`.

**¿Funciona con Claude Code?**
Sí — es, de hecho, el caso de uso principal del motor `native`: Claude Code ejecuta el script, lee el brief impreso, e implementa el fix con sus propias herramientas (Read/Edit/Bash).

**¿Puedo usarlo con un agente que no sea Claude ni Gemini?**
Sí, siempre que ese agente pueda ejecutar un comando de shell y leer su salida. Adapta las instrucciones de `CLAUDE.md.example`/`AGENTS.md.example` al mecanismo de comandos personalizados de tu herramienta.

**¿Qué pasa si mi equipo ya tenía fixes documentados en Markdown?**
`apply-fix` los puede leer directamente (ver [Formatos de fix soportados](#formatos-de-fix-soportados)); no necesitas migrarlos a YAML para empezar a usar la herramienta, aunque `generate-fix` sigue produciendo YAML para los fixes nuevos.

---

## Contribuir

Este repositorio es la fuente de verdad del flujo de trabajo de fixes — los cambios aquí se propagan (vía copia/vendorización) a los proyectos que lo instalan. Antes de modificar `apply-fix.py` o `generate-fix.py`:

- Mantén el motor `native` sin dependencias de un proveedor de IA específico — es el corazón de por qué esta herramienta es portátil.
- Si agregas una integración nueva (otro motor, otro formato de fix), hazla opt-in y documenta el flag correspondiente en este README.
- Prueba ambos motores (`native` y `gemini`) antes de abrir un PR si tu cambio toca lógica compartida entre ambos.

---

## Licencia y propiedad

© [Master Tech Team](https://mastertechteam.com). Todos los derechos reservados salvo que se indique lo contrario en un archivo `LICENSE` de este repositorio.
