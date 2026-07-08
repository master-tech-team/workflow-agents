# Fixes Automation Agent (Antigravity & Claude)

Este repositorio contiene un conjunto de herramientas genéricas y portátiles para la administración y ejecución de fixes (correcciones y refactorizaciones) utilizando prompts técnicos estructurados en formato YAML. Permite automatizar la creación de prompts de fixes de manera contextualizada y la ejecución posterior de forma segura y delimitada en cualquier proyecto.

---

## Estructura de Carpetas

Las herramientas están diseñadas para interactuar con la siguiente estructura de carpetas de fixes:

```
<proyecto_raiz>/
  fixes-config.yaml              # Configuración local del repositorio
  fixes/                         # Carpeta raíz de los fixes (por defecto)
    00-indice.md                 # Índice unificado de todos los fixes
    global/                      # Contexto global/multiservicio
      00-indice.md
      10-auth-vulnerabilidad.yaml
    <nombre-proyecto-1>/         # Carpeta específica para el proyecto 1
      00-indice.md
      50-fix-component.yaml
      50.1-relacionado.yaml
```

---

## Instalación y Configuración

1. **Requisitos Previos**:
   Asegúrate de tener instalado Python 3 y el SDK de Antigravity:
   ```bash
   pip3 install google-antigravity
   ```

2. **Clave de API**:
   Consigue una clave de Gemini API en [Google AI Studio](https://aistudio.google.com/app/api-keys) y configúrala en el archivo `.env` de tu proyecto o exporta la variable de entorno:
   ```bash
   export GEMINI_API_KEY="tu_clave_aqui"
   ```

3. **Archivo de Configuración (`fixes-config.yaml`)**:
   Crea un archivo `fixes-config.yaml` en la raíz de tu proyecto para indicarle a las herramientas dónde encontrar los fixes y cuáles son los subproyectos:
   ```yaml
   # Directorio donde se guardan los fixes
   fixes_dir: "fixes"

   # Lista de proyectos o componentes activos en el repositorio
   projects:
     - name: "frontend"
       path: "src/frontend"
     - name: "backend"
       path: "src/backend"
   ```

4. **Autocompletado de Slash Commands en Gemini (Opcional)**:
   Para registrar los comandos personalizados (`/generate-fix`, `/exec-fix`, `/import-context`) en el menú autocompletable del chat de Gemini, copia la carpeta de skills al directorio de agentes:
   ```bash
   mkdir -p .agents
   cp -r tools/fixes-agent/skills .agents/
   ```


---

## Comandos Disponibles

### 1. `generate-fix` (Generador de Fixes)
Genera un prompt técnico detallado para Claude en formato YAML a partir de una descripción en lenguaje natural.

* **Uso Interactivo**:
  Ejecuta el script sin parámetros para seleccionar el proyecto de una lista y escribir la descripción interactivamente:
  ```bash
  ./generate-fix
  ```

* **Uso vía CLI**:
  ```bash
  ./generate-fix --project backend --problem "Optimizar consultas SQL en el endpoint de transacciones para evitar N+1"
  ```

#### Lógica de Versionado de `generate-fix`:
* El agente analiza el archivo `00-indice.md` y busca si existe un fix relacionado con el problema planteado.
* Si existe un fix relacionado (ej. `82`), el script creará la sub-versión siguiente: `82.1-*.yaml`.
* Si no existe un fix relacionado, buscará el número máximo entero y lo incrementará en 1 (ej. si el máximo es `83`, generará `84-*.yaml`).
* Escribirá el archivo YAML en la subcarpeta del proyecto seleccionado e insertará una nueva entrada en `00-indice.md` en estado **Pendiente**.

---

### 2. `exec-fix` (Ejecutor de Fixes)
Lee el archivo YAML del fix y arranca de forma segura un agente de Antigravity para resolver el problema aplicando las instrucciones dadas.

* **Uso**:
  ```bash
  # Ejecutar pasando la clave (ID o parte del nombre)
  ./exec-fix 82.1
  
  # O pasando el path directo al archivo YAML
  ./exec-fix fixes/frontend/82.1-loader.yaml
  ```

#### Medidas de Seguridad de `exec-fix`:
* **Delimitación de Escritura (`can_modify`)**: El script lee la propiedad `can_modify` del YAML de fix y configura dinámicamente políticas de seguridad en el SDK de Antigravity. El agente **únicamente** tendrá permisos de escritura sobre estos archivos. Cualquier intento de modificar archivos fuera de este rango será bloqueado de inmediato.
* **Control de Comandos de Shell**: Por defecto, los comandos de terminal del agente requerirán autorización del usuario antes de ejecutarse. Si deseas permitir la ejecución libre de comandos, puedes añadir la bandera `--allow-commands`:
  ```bash
  ./exec-fix 82.1 --allow-commands
  ```
* **Trazabilidad**: Una vez completado exitosamente el fix, el script te preguntará si deseas marcar el fix como completado. De confirmarlo, actualizará el estado a `Resuelto` en el YAML y moverá automáticamente la entrada correspondiente al bloque de `## Implementados` en el archivo `00-indice.md`.
