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
  - [1. Importar Contexto Histórico (`import-context`)](#1-importar-contexto-histórico-import-context)
  - [2. Diseño de la Solución Técnica (`generate-fix`)](#2-diseño-de-la-solución-técnica-generate-fix)
  - [3. Programación y Validación (`apply-fix`)](#3-programación-y-validación-apply-fix)
  - [4. Casos de Uso para Testers (`test-cases`)](#4-casos-de-uso-para-testers-test-cases)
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
|   |   |-- generate-fix.md
|   |   |-- apply-fix.md
|   |   |-- import-context.md
|   |   `-- test-cases.md
|   `-- skills/                      <-- Adaptadores de Skill para Antigravity / Cursor
|       |-- generate-fix/SKILL.md
|       |-- apply-fix/SKILL.md
|       |-- import-context/SKILL.md
|       `-- test-cases/SKILL.md
|
|-- .ia/                             <-- Carpeta unificada de IA y configuraciones
|   |-- shared/                      <-- Fuente de verdad compartida (solo lectura para ejecución)
|   |   `-- fixes/
|   |       |-- generate-fix-prompt.yaml
|   |       |-- apply-fix-prompt.yaml
|   |       |-- import-context-prompt.yaml
|   |       |-- test-cases-prompt.yaml
|   |       `-- templates/           <-- Plantillas que se copian a cada scope real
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

El flujo de trabajo estándar consta de tres comandos principales de fixes y uno de análisis de pruebas, ejecutados en el chat de tu agente:

```mermaid
graph TD
    A[Fixes antiguos/legados] -->|/import-context| B[Migración e indexado de historial]
    C[Reporte de bug / refactor] -->|/generate-fix| D[Crear YAML de Fix en pending y actualizar índice]
    D -->|/apply-fix| E[Escribir código, validar tests y mover a implemented]
    F[Código y Funciones] -->|/test-cases| G[Generar casos de uso para testers]
```

### 1. Importar Contexto Histórico (`import-context`)
Cuando tienes fixes antiguos documentados en texto libre (Markdown o formatos YAML antiguos) y quieres integrarlos en el historial estructurado de este proyecto:
- **Comando**: `/import-context <ruta_directorio_antiguo>`
- **Acción**: La IA leerá los archivos de la ruta especificada de forma inteligente, extraerá su contenido (título, descripción, archivos afectados, etc.), los estructurará bajo el nuevo formato YAML y los ubicará en la carpeta del proyecto correspondiente en estado `implemented`. Finalmente, generará un reporte de importación y eliminará la carpeta temporal de origen para evitar re-importaciones redundantes.

### 2. Diseño de la Solución Técnica (`generate-fix`)
Cuando se reporta un nuevo problema o requerimiento técnico:
- **Comando**: `/generate-fix <descripción del problema>`
- **Acción**: La IA deduce el módulo (scope) afectado en tu base de código, crea las carpetas de salida correspondientes en `.ia/results/fixes/<scope>/` si no existen (copiando las plantillas de `ejecuciones.md` e `impacto-documentacion-funcional.md`), genera un identificador único secuencial y un hash aleatorio, escribe un borrador estructurado en YAML bajo `.ia/results/fixes/<scope>/pending/` detallando el plan sugerido, las restricciones de seguridad y el plan de pruebas, e inserta la fila correspondiente en el índice maestro `00-indice.md`.

### 3. Programación y Validación (`apply-fix`)
Cuando el desarrollador da luz verde para codificar la solución:
- **Comando**: `/apply-fix <hash_o_ID_del_fix>`
- **Acción**: La IA lee el archivo YAML correspondiente bajo `pending/`, revisa los archivos que tiene permitido modificar (`scope.affected_paths`), escribe los cambios de código correspondientes en tu editor, ejecuta las pruebas y comandos de compilación indicados en `validation.commands`, actualiza el estado del YAML a `"implemented"` llenando los campos de la rama, commit y metadatos de validación, mueve el archivo YAML a `implemented/`, actualiza el índice `00-indice.md` y registra la ejecución en la bitácora local del módulo.

### 4. Casos de Uso para Testers (`test-cases`)
Cuando se necesita extraer u obtener los casos de uso para verificar la calidad de un módulo/proyecto específico:
- **Comando**: `/test-cases <nombre_del_proyecto>`
- **Acción**: La IA localiza el proyecto indicado (usando `fixes-config.yaml` o buscando carpetas), analiza su estructura y código fuente (vistas, controladores, endpoints y archivos de prueba), e identifica los casos de uso principales, flujos normales y escenarios de borde. Genera y guarda un reporte detallado en Markdown en `.ia/results/tests/<proyecto>/casos-uso-testers.md` y muestra los resultados estructurados en el chat.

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

---

## Licencia y Propiedad

© [Master Tech Team](https://mastertechteam.com). Todos los derechos reservados salvo que se indique lo contrario en un archivo `LICENSE` de este repositorio.
