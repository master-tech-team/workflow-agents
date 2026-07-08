#!/usr/bin/env python3
import os
import sys
import yaml
import json
import argparse
import asyncio
import re
import secrets
from pathlib import Path
from pydantic import BaseModel
from dotenv import load_dotenv

# Asegurar que se carguen las variables de entorno de .env
load_dotenv()

YAML_SCHEMA_TEMPLATE = r"""
schema_version: 1
source_versioned_file: <ruta_relativa_al_proyecto_del_archivo_yaml>
title: "Fix <KEY> — <Título Descriptivo Corto en Español>"
meta:
  fix_id: '<KEY>' # e.g. 'fx-d3f8a1-toolbar-color' o 'fx-a1b2c3.1-sidebar-menu'
  module: <nombre-modulo-descriptivo-slug>
  version: 1.0
  status: Pendiente # Siempre inicia en 'Pendiente'
  affected_components:
    - <proyecto_afectado>
  purpose: "<Descripción resumida del propósito del fix>"
  can_modify:
    - <ruta_a_archivo_permitido_para_modificar_1>
  cannot_modify:
    - <ruta_a_archivo_que_no_se_debe_tocar_por_seguridad_1>
  confidence: high
  detected_framework: <framework_si_aplica>

preparacion_de_contexto_ia:
  - "Instrucción de análisis de contexto 1..."

pasos_mecanicos:
  - "Instrucción de cambio de código detallada 1..."

pruebas_de_verificacion:
  - "Cómo verificar el cambio..."

cierre_y_trazabilidad:
  pregunta: "¿Qué resolvimos en este fix?"
  respuesta: "<Qué se resolverá cuando se ejecute este fix>"
"""


# Estructura de salida deseada para el motor gemini
class GeneratedFixResponse(BaseModel):
    version_key: str  # e.g., "fx-d3f8a1-toolbar-color" or "fx-d3f8a1.1-toolbar-color"
    slug: str         # e.g., "toolbar-color"
    title: str        # e.g., "Fix fx-d3f8a1 — Corregir Color de Barra Lateral"
    yaml_content: str # El contenido YAML completo
    explanation: str  # Explicación de por qué se eligió esta clave y qué se analizó
    index_updated_content: str # El contenido completo actualizado de 00-indice.md


def load_config():
    """Carga la configuración desde fixes-config.yaml."""
    default_config = {
        "fixes_dir": "fixes",
        "projects": []
    }

    current = Path.cwd()
    config_paths = [
        current / "fixes-config.yaml",
        current / "tools" / "fixes-agent" / "fixes-config.yaml"
    ]

    for path in config_paths:
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    config = yaml.safe_load(f)
                    if config:
                        return {**default_config, **config}
            except Exception as e:
                print(f"Advertencia: Error al leer configuración en {path}: {e}")

    return default_config


def init_directory_structure(fixes_dir, projects):
    """Crea la estructura de carpetas de fixes si no existe."""
    fixes_path = Path(fixes_dir)
    fixes_path.mkdir(parents=True, exist_ok=True)

    (fixes_path / "global").mkdir(parents=True, exist_ok=True)

    for proj in projects:
        proj_name = proj.get("name") if isinstance(proj, dict) else proj
        if proj_name:
            (fixes_path / proj_name).mkdir(parents=True, exist_ok=True)

    index_file = fixes_path / "00-indice.md"
    if not index_file.exists():
        with open(index_file, "w", encoding="utf-8") as f:
            f.write("# Indice de fixes para Claude Code\n\n## Implementados\n\n## P0\n\n## P1\n\n## P2\n\n## P3\n")

    return index_file


def list_existing_fixes(fixes_dir):
    """Escanea la carpeta de fixes y subcarpetas para listar todos los fixes existentes."""
    fixes_path = Path(fixes_dir)
    fix_files = []

    for file in fixes_path.glob("**/*"):
        if file.is_file() and file.suffix in [".yaml", ".yml", ".md"]:
            if file.name == "00-indice.md":
                continue
            rel_path = file.relative_to(fixes_path)
            fix_files.append(str(rel_path))

    return fix_files


def print_native_briefing(project, problem, fixes_dir, index_content, existing_fixes, new_hash):
    """Imprime el brief de análisis/generación para que el agente que invoca este script
    (Claude Code, Gemini u otro) escriba el YAML y actualice el índice directamente.
    Este modo NO invoca ningún modelo externo ni requiere API keys."""
    print("\n=== TAREA PARA EL AGENTE (motor: native) ===")
    print("No se ha invocado ningún modelo externo. TÚ, el agente que está ejecutando esta")
    print("sesión, debes:")
    print("  1. Analizar los fixes existentes listados abajo y decidir si este problema está")
    print("     relacionado con alguno ya registrado en el índice.")
    print("     - Si hay relación (ej. 'fx-a1b2c3-sidebar-menu' o '82-admin-...'), versiona")
    print("       este fix como sub-versión: 'fx-a1b2c3.1-slug' o '82.1-slug'.")
    print("     - Si NO hay relación, usa una clave nueva con el hash propuesto abajo:")
    print("       'fx-<hash>-<slug>'.")
    print(f"  2. Escribir el archivo YAML resultante en: {fixes_dir}/{project}/<clave>.yaml")
    print(f"     usando el esquema requerido (ver abajo).")
    print(f"  3. Insertar una entrada para el nuevo fix en {fixes_dir}/00-indice.md bajo la")
    print("     sección de prioridad correspondiente (## P0, ## P1, ## P2 o ## P3), con el")
    print("     formato: `- `<subcarpeta>/<clave_completa>.yaml` - v1.0. <Descripción corta>`")
    print("     conservando intacto el resto del contenido del índice.")

    print("\n--- PROYECTO AFECTADO ---")
    print(project)

    print("\n--- DESCRIPCIÓN DEL PROBLEMA ---")
    print(problem)

    print(f"\n--- HASH PROPUESTO (usar solo si no hay fix relacionado) ---\n{new_hash}")

    print("\n--- FIXES EXISTENTES EN DISCO ---")
    print(json.dumps(existing_fixes, indent=2) if existing_fixes else "(ninguno)")

    print("\n--- CONTENIDO ACTUAL DE 00-indice.md ---")
    print(index_content)

    print("\n--- ESQUEMA YAML REQUERIDO ---")
    print(YAML_SCHEMA_TEMPLATE)


async def run_gemini_engine(project, problem, fixes_dir, index_content, existing_fixes, new_hash):
    """Motor opcional: delega el análisis y la redacción del YAML a un agente autónomo de
    Antigravity/Gemini. Requiere `pip3 install google-antigravity` y GEMINI_API_KEY.
    Úsalo solo si quieres generación desatendida sin un agente conversacional al mando."""
    try:
        from google.antigravity import Agent, LocalAgentConfig
    except ImportError:
        print("Error: No se pudo importar 'google.antigravity'.")
        print("Instálalo con: pip3 install google-antigravity")
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Error: --engine gemini requiere la variable de entorno GEMINI_API_KEY.")
        print("Configúrala en tu entorno o en un archivo .env en la raíz del proyecto.")
        sys.exit(1)

    system_instruction = r"""
    Eres un arquitecto de software experto. Tu tarea es generar un prompt técnico estructurado en YAML para Claude Code o Antigravity que describa cómo solucionar un problema específico de programación en este proyecto.

    Recibirás:
    1. El proyecto afectado (o 'global').
    2. La descripción del problema/tensión a resolver.
    3. El contenido del archivo de índice de fixes existente (`00-indice.md`).
    4. La lista de archivos de fixes existentes en el repositorio.
    5. Un nuevo hash aleatorio propuesto (`new_hash`).

    Tus objetivos de análisis y generación:
    1. ANALIZAR los fixes existentes en el índice para buscar relaciones:
       - Debes revisar si existe algún fix anterior que resuelva algo similar o que deba ser complementado/refactorizado por este.
       - Si encuentras un fix relacionado, por ejemplo, uno con clave `fx-a1b2c3-sidebar-menu` o `82-admin-switch-community-refresh`, debes versionar este nuevo fix como una sub-versión.
         - Si el fix relacionado tenía clave `fx-a1b2c3-sidebar-menu`, la nueva clave será `fx-a1b2c3.1-sidebar-menu-refinement` (o `fx-a1b2c3.2-` si el `.1` ya existía).
         - Si el fix relacionado era numérico tradicional (ej. `82-admin-...`), la nueva clave será `82.1-admin-...` para mantener la trazabilidad.
       - Si NO encuentras ningún fix relacionado o es una tarea totalmente nueva, debes crear una clave base nueva utilizando el hash propuesto: `fx-<new_hash>-<slug>`.
         - e.g., `fx-d3f8a1-toolbar-color` (donde `d3f8a1` es el `new_hash` proporcionado y `toolbar-color` es el slug representativo).

    2. GENERAR el contenido del YAML del fix respetando estrictamente esta estructura:
    """ + YAML_SCHEMA_TEMPLATE + r"""

    3. ACTUALIZAR el archivo `00-indice.md`:
       - Añade una entrada para el nuevo fix bajo la sección de prioridad correspondiente (## P0, ## P1, ## P2, etc. según la importancia del problema).
       - El formato debe seguir la convención: `- \`<subcarpeta>/<clave_completa>.yaml\` - v1.0. <Descripción corta del cambio y relación si aplica>`.
       - Por ejemplo: `- \`frontend/fx-d3f8a1-toolbar-color.yaml\` - v1.0. Corregir color de fondo de barra lateral.`
       - Asegúrate de conservar intacto todo el contenido anterior del índice.
    """

    prompt = f"""
    --- INFORMACIÓN DE ENTRADA ---
    Proyecto Afectado: {project}
    Descripción del Problema:
    {problem}
    Hash Propuesto para Fix Nuevo: {new_hash}

    --- LISTA DE FIXES EXISTENTES EN EL DISCO ---
    {json.dumps(existing_fixes, indent=2)}

    --- CONTENIDO ACTUAL DE 00-INDICE.MD ---
    ```markdown
    {index_content}
    ```
    """

    config = LocalAgentConfig(
        system_instructions=system_instruction,
        response_schema=GeneratedFixResponse,
        api_key=api_key
    )

    print(f"\nGenerando fix con el Agente de Antigravity (Gemini) usando hash propuesto '{new_hash}'...")
    async with Agent(config) as agent:
        response = await agent.chat(prompt)
        structured_data = await response.structured_output()
        return structured_data


def resolve_project_and_problem(args, project_names):
    project = args.project
    if not project:
        print("\n--- Selecciona el proyecto afectado ---")
        print("0. global (Afecta a múltiples componentes)")
        for idx, name in enumerate(project_names, start=1):
            print(f"{idx}. {name}")

        while True:
            try:
                choice = input("\nSelecciona una opción (número o nombre): ").strip()
                if choice == "0" or choice.lower() == "global":
                    project = "global"
                    break
                elif choice.isdigit():
                    num = int(choice)
                    if 1 <= num <= len(project_names):
                        project = project_names[num - 1]
                        break
                elif choice in project_names:
                    project = choice
                    break
                print("Opción inválida. Intenta de nuevo.")
            except (KeyboardInterrupt, EOFError):
                print("\nOperación cancelada.")
                sys.exit(0)

    problem = args.problem
    if not problem:
        print("\n--- Describe la tarea, bug o refactorización a resolver ---")
        problem = input("Descripción: ").strip()
        if not problem:
            print("Error: La descripción no puede estar vacía.")
            sys.exit(1)

    return project, problem


def main():
    parser = argparse.ArgumentParser(
        description="Genera un prompt técnico de fix en formato YAML. Por defecto (motor "
                     "'native') no invoca ningún modelo: imprime un brief de análisis para que "
                     "el agente que te está atendiendo (Claude, Gemini, etc.) escriba el YAML "
                     "y actualice el índice directamente."
    )
    parser.add_argument("-p", "--project", type=str, help="Nombre del proyecto afectado (ej. frontend, backend, global)")
    parser.add_argument("-m", "--problem", type=str, help="Descripción del problema o la refactorización a realizar")
    parser.add_argument("--engine", choices=["native", "gemini"], default="native",
                         help="'native' (default): imprime el brief para que el agente actual redacte el YAML y "
                              "actualice el índice. 'gemini': delega el análisis y la redacción a un agente autónomo "
                              "de Antigravity/Gemini (requiere GEMINI_API_KEY).")
    args = parser.parse_args()

    config = load_config()
    fixes_dir = config.get("fixes_dir", "fixes")
    projects_list = config.get("projects", [])
    project_names = [p.get("name") if isinstance(p, dict) else p for p in projects_list]

    project, problem = resolve_project_and_problem(args, project_names)

    print(f"\nInicializando estructura de directorios en '{fixes_dir}'...")
    index_file_path = init_directory_structure(fixes_dir, projects_list)

    print("Escaneando fixes existentes para contexto...")
    existing_fixes = list_existing_fixes(fixes_dir)

    new_hash = secrets.token_hex(3)

    with open(index_file_path, "r", encoding="utf-8") as f:
        index_content = f.read()

    if args.engine == "gemini":
        try:
            result = asyncio.run(run_gemini_engine(project, problem, fixes_dir, index_content, existing_fixes, new_hash))
        except Exception as e:
            print(f"\nError al ejecutar el agente de IA: {e}")
            sys.exit(1)

        if not result:
            print("\nError: El agente no pudo generar una respuesta con el formato esperado.")
            sys.exit(1)

        version_key = result.get("version_key")
        yaml_content = result.get("yaml_content")
        index_updated_content = result.get("index_updated_content")
        explanation = result.get("explanation")

        clean_key = re.sub(r"[^\w.-]", "", version_key)

        yaml_filename = f"{clean_key}.yaml"
        dest_dir = Path(fixes_dir) / project
        dest_dir.mkdir(parents=True, exist_ok=True)
        yaml_path = dest_dir / yaml_filename

        print(f"\nAnálisis del Agente:\n{explanation}\n")

        print(f"Escribiendo fix en: {yaml_path}")
        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(yaml_content)

        print(f"Actualizando índice en: {index_file_path}")
        with open(index_file_path, "w", encoding="utf-8") as f:
            f.write(index_updated_content)

        print("\n¡Fix generado con éxito!")
    else:
        print_native_briefing(project, problem, fixes_dir, index_content, existing_fixes, new_hash)


if __name__ == "__main__":
    main()
