#!/usr/bin/env python3
import os
import sys
import yaml
import json
import argparse
import asyncio
import re
import secrets
import hashlib
import subprocess
import unicodedata
from datetime import datetime
from pathlib import Path
from pydantic import BaseModel
from dotenv import load_dotenv

# Asegurar que se carguen las variables de entorno de .env
load_dotenv()

FIX_TEMPLATE_RAW = r"""fix_id: "{fix_id}"
hash: "{hash}"
status: "pending"
project:
  key: "{project_key}"
  type: "{project_type}"
  framework: "{project_framework}"
title: "{title}"
problem:
  description: >
    {problem_description}
  symptoms:
    - "Síntoma observable 1"
    - "Síntoma observable 2"
  expected_behavior: >
    Describir cómo debería comportarse el sistema.
resolved_question:
  question: "¿Qué resolvimos en este fix?"
  answer: >
    Explicar de forma clara qué se corrige, qué mejora y qué queda protegido.
context:
  summary: >
    Contexto mínimo para implementar el fix sin leer todo el repo.
  related_fixes: []
  legacy_references: []
scope:
  affected_paths:
    - "ruta/archivo.ext"
  allowed_changes:
    - "Cambios permitidos"
  out_of_scope:
    - "Cambios que no deben hacerse"
root_cause_analysis:
  suspected_causes:
    - "Causa probable"
  files_to_inspect_first:
    - "ruta/archivo.ext"
implementation:
  strategy:
    - "Estrategia técnica concreta"
  steps:
    - "Paso 1"
    - "Paso 2"
    - "Paso 3"
  refactor_notes:
    - "Refactorizar solo si reduce riesgo o elimina duplicidad clara."
    - "No cambiar arquitectura completa si el fix puede resolverse de forma localizada."
security:
  considerations:
    - "Validar entradas."
    - "No exponer secretos, tokens ni datos sensibles."
    - "No confiar en parámetros del cliente sin validación."
    - "Evitar inyección SQL, XSS, CSRF o escalamiento de permisos según aplique."
  forbidden:
    - "No hardcodear credenciales."
    - "No desactivar validaciones de seguridad."
    - "No silenciar errores críticos sin logging controlado."
quality:
  best_practices:
    - "Mantener cambios pequeños y revisables."
    - "Usar nombres claros."
    - "Eliminar duplicidad solo cuando sea seguro."
    - "Respetar patrones existentes del proyecto."
    - "Agregar comentarios solo cuando expliquen una decisión no obvia."
validation:
  commands:
    - "npm run lint"
    - "npm run build"
    - "npm test"
  manual_checks:
    - "Validar flujo afectado."
    - "Validar caso normal."
    - "Validar caso de error."
  acceptance_criteria:
    - "El problema original queda resuelto."
    - "No se rompe funcionalidad relacionada."
    - "El fix queda registrado como implemented al aplicarse."
rollback:
  plan:
    - "Revertir archivos modificados."
    - "Restaurar comportamiento anterior."
    - "Dejar nota en implementation_record."
implementation_record:
  implemented_at: null
  implemented_by: null
  git_branch: null
  commit_hash: null
  modified_files: []
  validations_run: []
  result: null
  notes: null
"""

# Estructura de salida deseada para el motor gemini
class GeneratedFixResponse(BaseModel):
    fix_id: str       # e.g., "FX-20260708-1325-a7f3c91b-login-timeout"
    hash: str         # e.g., "a7f3c91b"
    title: str        # e.g., "Corregir timeout en login"
    yaml_content: str # El contenido YAML completo
    explanation: str  # Explicación de por qué se eligió esta clave y qué se analizó

def load_config():
    """Carga la configuración desde fixes-config.yaml."""
    default_config = {
        "fixes_dir": "prompts/ai/fixes",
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

def detect_projects():
    """Detecta automáticamente si el repositorio es monorepo y lista sus proyectos."""
    cwd = Path.cwd()
    projects = []
    
    # Revisar carpetas del monorepo
    for sub in ["apps", "packages"]:
        p = cwd / sub
        if p.exists() and p.is_dir():
            for child in p.iterdir():
                if child.is_dir() and not child.name.startswith("."):
                    projects.append({
                        "name": f"{sub}-{child.name}",
                        "path": str(child.relative_to(cwd))
                    })
                    
    # Revisar carpetas raíz comunes
    for sub in ["frontend", "backend", "api", "web", "mobile"]:
        p = cwd / sub
        if p.exists() and p.is_dir():
            projects.append({
                "name": sub,
                "path": sub
            })
            
    # Src fallback
    src = cwd / "src"
    if src.exists() and src.is_dir() and not projects:
        projects.append({
            "name": "src",
            "path": "src"
        })
        
    # Si no se detectó nada, usar shared
    if not projects:
        projects.append({
            "name": "shared",
            "path": ""
        })
        
    return projects

def init_directory_structure(fixes_dir, projects_list, project_key):
    """Crea la estructura de carpetas de fixes si no existe."""
    fixes_path = Path(fixes_dir)
    fixes_path.mkdir(parents=True, exist_ok=True)

    all_project_keys = [p.get("name") if isinstance(p, dict) else p for p in projects_list]
    if "shared" not in all_project_keys:
        all_project_keys.append("shared")
    if "global" not in all_project_keys:
        all_project_keys.append("global")
    if project_key and project_key not in all_project_keys:
        all_project_keys.append(project_key)

    for proj in all_project_keys:
        if proj:
            (fixes_path / proj / "pending").mkdir(parents=True, exist_ok=True)
            (fixes_path / proj / "implemented").mkdir(parents=True, exist_ok=True)
            (fixes_path / proj / "archived").mkdir(parents=True, exist_ok=True)

    index_file = fixes_path / "00-index.yaml"
    if not index_file.exists():
        projects_dict = {}
        for proj in projects_list:
            name = proj.get("name") if isinstance(proj, dict) else proj
            path = proj.get("path") if isinstance(proj, dict) else ""
            projects_dict[name] = {
                "description": f"Proyecto/Componente {name}",
                "paths": [path] if path else []
            }
        
        index_data = {
            "index_version": "1.0",
            "base_path": str(fixes_dir),
            "last_updated": datetime.now().isoformat(timespec='seconds'),
            "projects": projects_dict,
            "fixes": []
        }
        with open(index_file, "w", encoding="utf-8") as f:
            yaml.safe_dump(index_data, f, allow_unicode=True, sort_keys=False)

    return index_file

def get_git_branch():
    try:
        res = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True)
        return res.stdout.strip()
    except Exception:
        return "main"

def get_repo_name():
    return Path.cwd().name

def get_author():
    try:
        res = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, check=True)
        if res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    try:
        return os.getlogin() or os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"
    except Exception:
        return os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"

def generate_short_hash(fixes_dir, project_key, problem_desc):
    repo_name = get_repo_name()
    git_branch = get_git_branch()
    problem_norm = re.sub(r"[^a-zA-Z0-9]", "", problem_desc).lower()
    timestamp = datetime.now().isoformat()
    author = get_author()
    
    try:
        input_str = f"{repo_name}:{project_key}:{git_branch}:{problem_norm}:{timestamp}:{author}"
        sha = hashlib.sha256(input_str.encode("utf-8")).hexdigest()
        return sha[:8]
    except Exception:
        alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
        while True:
            candidate = "".join(secrets.choice(alphabet) for _ in range(8))
            fixes_path = Path(fixes_dir)
            matches = list(fixes_path.glob(f"**/*{candidate}*"))
            if not matches:
                return candidate

def slugify(text):
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s-]', '', text)
    text = re.sub(r'[\s-]+', '-', text).strip('-')
    words = text.split('-')
    if len(words) > 5:
        text = "-".join(words[:5])
    return text or "fix"

def list_existing_fixes(fixes_dir):
    fixes_path = Path(fixes_dir)
    fix_files = []
    if not fixes_path.exists():
        return fix_files

    for file in fixes_path.glob("**/*"):
        if file.is_file() and file.suffix in [".yaml", ".yml", ".md"]:
            if file.name in ["00-index.yaml", "00-indice.md", "00-index.yml"]:
                continue
            rel_path = file.relative_to(fixes_path)
            fix_files.append(str(rel_path))
    return fix_files

def check_legacy_fixes():
    legacy_dir = Path("prompts/claude-code/fixes")
    if legacy_dir.exists() and legacy_dir.is_dir():
        index_md = legacy_dir / "00-indice.md"
        if index_md.exists():
            try:
                with open(index_md, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception:
                pass
    return None

def print_native_briefing(project, problem, fixes_dir, index_data, existing_fixes, new_hash, slug, date_str, time_str, related_fixes):
    fix_id = f"FX-{date_str}-{time_str}-{new_hash}-{slug}"
    sugerido_path = f"{fixes_dir}/{project}/pending/{fix_id}.yaml"
    
    yaml_schema = FIX_TEMPLATE_RAW.format(
        fix_id=fix_id,
        hash=new_hash,
        project_key=project,
        project_type="unknown",
        project_framework="unknown",
        title=f"Fix {new_hash} — {problem[:50]}",
        problem_description=problem
    )

    print("\n=== TAREA PARA EL AGENTE (motor: native) ===")
    print("No se ha invocado ningún modelo externo. TÚ, el agente que está ejecutando esta")
    print("sesión, debes:")
    print("  1. Analizar los fixes existentes y la relación descrita abajo.")
    print("  2. Escribir el archivo YAML de fix en la ruta sugerida.")
    print("  3. Registrar la entrada en prompts/ai/fixes/00-index.yaml.")
    print("  4. Responder claramente indicando qué se corrige y protege en el fix.")

    print("\n--- DETALLES DEL FIX SUGERIDO ---")
    print(f"Archivo sugerido: {sugerido_path}")
    print(f"Hash corto: {new_hash}")
    print(f"Proyecto detectado: {project}")
    print(f"¿Qué resolvimos en este fix?: (Explicar en tu respuesta qué corrige y protege)")

    print("\n--- FIXES RELACIONADOS ENCONTRADOS ---")
    if related_fixes:
        for f in related_fixes:
            print(f"- {f.get('fix_id')} (estado: {f.get('status')}) - {f.get('title')}")
    else:
        print("(ninguno)")

    print("\n--- FIX YAML GENERADO ---")
    print(yaml_schema)

    print("\n--- CONTENIDO ACTUAL DE 00-index.yaml ---")
    print(yaml.safe_dump(index_data, allow_unicode=True, sort_keys=False))

async def run_gemini_engine(project, problem, fixes_dir, index_data, existing_fixes, new_hash, slug, date_str, time_str):
    try:
        from google.antigravity import Agent, LocalAgentConfig
    except ImportError:
        print("Error: No se pudo importar 'google.antigravity'.")
        print("Instálalo con: pip3 install google-antigravity")
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Error: --engine gemini requiere la variable de entorno GEMINI_API_KEY.")
        sys.exit(1)

    system_instruction = r"""
    Eres un arquitecto de software experto. Tu tarea es generar un prompt técnico estructurado en YAML para Claude Code o Antigravity que describa cómo solucionar un problema específico de programación en este proyecto.

    Recibirás:
    1. El proyecto afectado (o 'global').
    2. La descripción del problema/tensión a resolver.
    3. El contenido del archivo de índice de fixes existente (`00-index.yaml`).
    4. La lista de archivos de fixes existentes en el repositorio.
    5. Un nuevo hash aleatorio propuesto (`new_hash`).
    6. El slug sugerido, fecha y hora.

    Tus objetivos de análisis y generación:
    1. GENERAR el contenido del YAML del fix respetando estrictamente esta estructura:
    """ + FIX_TEMPLATE_RAW.format(
        fix_id=f"FX-{date_str}-{time_str}-{new_hash}-{slug}",
        hash=new_hash,
        project_key=project,
        project_type="unknown",
        project_framework="unknown",
        title="Título descriptivo",
        problem_description=problem
    ) + r"""
    Ensure the YAML is valid.
    """

    prompt = f"""
    --- INFORMACIÓN DE ENTRADA ---
    Proyecto Afectado: {project}
    Descripción del Problema:
    {problem}
    Hash Propuesto: {new_hash}
    Slug: {slug}
    Fecha: {date_str}
    Hora: {time_str}

    --- LISTA DE FIXES EXISTENTES EN EL DISCO ---
    {json.dumps(existing_fixes, indent=2)}

    --- CONTENIDO ACTUAL DE 00-INDEX.YAML ---
    ```yaml
    {yaml.safe_dump(index_data, allow_unicode=True, sort_keys=False)}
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

def find_related_fixes(index_data, problem_desc):
    """Busca fixes relacionados en el índice basados en similitud de palabras clave."""
    if not index_data or "fixes" not in index_data:
        return []
    
    words = set(re.findall(r"\w+", problem_desc.lower()))
    # filtrar stopwords
    stopwords = {"el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "en", "para", "por", "con", "que", "y", "o", "a", "error", "bug", "fix", "login"}
    keywords = words - stopwords
    
    related = []
    for fix in index_data["fixes"]:
        score = 0
        title_words = set(re.findall(r"\w+", fix.get("title", "").lower()))
        summary_words = set(re.findall(r"\w+", fix.get("summary", "").lower()))
        
        common_title = keywords.intersection(title_words)
        common_summary = keywords.intersection(summary_words)
        
        if common_title:
            score += len(common_title) * 2
        if common_summary:
            score += len(common_summary)
            
        if score > 0:
            related.append(fix)
            
    return related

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
    fixes_dir = config.get("fixes_dir", "prompts/ai/fixes")
    projects_list = config.get("projects", [])
    if not projects_list:
        projects_list = detect_projects()
        
    project_names = [p.get("name") if isinstance(p, dict) else p for p in projects_list]

    project, problem = resolve_project_and_problem(args, project_names)

    print(f"\nInicializando estructura de directorios en '{fixes_dir}'...")
    index_file_path = init_directory_structure(fixes_dir, projects_list, project)

    print("Escaneando fixes existentes para contexto...")
    existing_fixes = list_existing_fixes(fixes_dir)
    legacy_md_index = check_legacy_fixes()

    with open(index_file_path, "r", encoding="utf-8") as f:
        index_data = yaml.safe_load(f) or {}

    new_hash = generate_short_hash(fixes_dir, project, problem)
    slug = slugify(problem)
    now = datetime.now()
    date_str = now.strftime("%Y%m%d")
    time_str = now.strftime("%H%M")
    
    related_fixes = find_related_fixes(index_data, problem)

    if args.engine == "gemini":
        try:
            result = asyncio.run(run_gemini_engine(project, problem, fixes_dir, index_data, existing_fixes, new_hash, slug, date_str, time_str))
        except Exception as e:
            print(f"\nError al ejecutar el agente de IA: {e}")
            sys.exit(1)

        if not result:
            print("\nError: El agente no pudo generar una respuesta con el formato esperado.")
            sys.exit(1)

        fix_id = result.get("fix_id")
        yaml_content = result.get("yaml_content")
        explanation = result.get("explanation")
        title = result.get("title")

        yaml_filename = f"{fix_id}.yaml"
        dest_dir = Path(fixes_dir) / project / "pending"
        dest_dir.mkdir(parents=True, exist_ok=True)
        yaml_path = dest_dir / yaml_filename

        print(f"\nAnálisis del Agente:\n{explanation}\n")

        print(f"Escribiendo fix en: {yaml_path}")
        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(yaml_content)

        # Actualizar índice
        index_data["last_updated"] = datetime.now().isoformat(timespec='seconds')
        if "fixes" not in index_data:
            index_data["fixes"] = []
            
        index_data["fixes"].append({
            "hash": new_hash,
            "fix_id": fix_id,
            "project_key": project,
            "status": "pending",
            "title": title,
            "path": str(yaml_path.resolve().relative_to(Path.cwd().resolve())),
            "related_fixes": [rf.get("hash") for rf in related_fixes],
            "legacy_references": [],
            "summary": problem[:100],
            "resolved": ""
        })

        print(f"Actualizando índice en: {index_file_path}")
        with open(index_file_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(index_data, f, allow_unicode=True, sort_keys=False)

        print("\n¡Fix generado con éxito!")
    else:
        # En modo nativo, también generamos el borrador del YAML en pending y actualizamos el índice
        # para ahorrarle trabajo manual propicio a errores al agente que lo consume
        fix_id = f"FX-{date_str}-{time_str}-{new_hash}-{slug}"
        yaml_filename = f"{fix_id}.yaml"
        dest_dir = Path(fixes_dir) / project / "pending"
        dest_dir.mkdir(parents=True, exist_ok=True)
        yaml_path = dest_dir / yaml_filename
        
        yaml_content = FIX_TEMPLATE_RAW.format(
            fix_id=fix_id,
            hash=new_hash,
            project_key=project,
            project_type="unknown",
            project_framework="unknown",
            title=f"Fix {new_hash} — {problem[:50]}",
            problem_description=problem
        )
        
        print(f"Escribiendo fix borrador en: {yaml_path}")
        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(yaml_content)
            
        index_data["last_updated"] = datetime.now().isoformat(timespec='seconds')
        if "fixes" not in index_data:
            index_data["fixes"] = []
            
        index_data["fixes"].append({
            "hash": new_hash,
            "fix_id": fix_id,
            "project_key": project,
            "status": "pending",
            "title": f"Fix {new_hash} — {problem[:50]}",
            "path": str(yaml_path.resolve().relative_to(Path.cwd().resolve())),
            "related_fixes": [rf.get("hash") for rf in related_fixes],
            "legacy_references": [],
            "summary": problem[:100],
            "resolved": ""
        })

        print(f"Actualizando índice en: {index_file_path}")
        with open(index_file_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(index_data, f, allow_unicode=True, sort_keys=False)
            
        print_native_briefing(project, problem, fixes_dir, index_data, existing_fixes, new_hash, slug, date_str, time_str, related_fixes)

if __name__ == "__main__":
    main()
