#!/usr/bin/env python3
import os
import sys
import yaml
import json
import argparse
import asyncio
import re
import subprocess
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()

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

FIX_EXTENSIONS = [".yaml", ".yml", ".md"]

def find_fix_file(fixes_dir, fix_key):
    """Busca el archivo de fix que coincida con la clave/hash proporcionada."""
    fixes_path = Path(fixes_dir)

    direct_path = Path(fix_key)
    if direct_path.exists() and direct_path.is_file():
        return direct_path

    direct_fixes_path = fixes_path / fix_key
    if direct_fixes_path.exists() and direct_fixes_path.is_file():
        return direct_fixes_path

    search_patterns = [
        f"*{fix_key}*.yaml",
        f"*{fix_key}*.yml",
        f"*{fix_key}*.md",
    ]

    matches = []
    for pattern in search_patterns:
        matches.extend(list(fixes_path.glob(f"**/{pattern}")))

    if matches:
        matches.sort(key=lambda p: len(p.name))
        return matches[0]

    return None

def get_git_branch():
    try:
        res = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True)
        return res.stdout.strip()
    except Exception:
        return "main"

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

def parse_md_fix(md_path):
    """Parser best-effort para fixes legados en Markdown."""
    with open(md_path, "r", encoding="utf-8") as f:
        content = f.read()

    title_match = re.search(r"(?m)^#\s+(.+)$", content)
    full_title = title_match.group(1).strip() if title_match else md_path.stem
    
    # Extraer campos sencillos
    fix_id_match = re.search(r"-\s*\*\*ID del fix:\*\*\s*`?([^`\n]+)`?", content)
    fix_id = fix_id_match.group(1).strip() if fix_id_match else md_path.stem
    
    return {
        "fix_id": fix_id,
        "hash": fix_id.split("-")[-2] if "-" in fix_id else fix_id,
        "status": "pending",
        "title": full_title,
        "problem": {
            "description": "Legacy Markdown Fix"
        },
        "resolved_question": {
            "answer": "Implementado"
        },
        "scope": {
            "affected_paths": []
        },
        "implementation": {
            "steps": ["Revisa las instrucciones del archivo Markdown"]
        },
        "validation": {
            "commands": []
        }
    }

def load_fix_data(fix_path):
    if fix_path.suffix in (".yaml", ".yml"):
        with open(fix_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    elif fix_path.suffix == ".md":
        return parse_md_fix(fix_path)
    raise ValueError(f"Formato de fix no soportado: {fix_path.suffix}")

def update_yaml_status_and_record(yaml_path, new_status="implemented", modified_files=None, validations=None, notes=None):
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        data["status"] = new_status

        record = data.get("implementation_record") or {}
        if not isinstance(record, dict):
            record = {}

        record["implemented_at"] = datetime.now().isoformat(timespec='seconds')
        record["implemented_by"] = get_author()
        record["git_branch"] = get_git_branch()
        try:
            res = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
            record["commit_hash"] = res.stdout.strip()
        except Exception:
            record["commit_hash"] = "unknown"

        record["modified_files"] = modified_files or []
        record["validations_run"] = validations or []
        record["result"] = "success" if new_status == "implemented" else "failed"
        record["notes"] = notes or "Implementado vía apply-fix"

        data["implementation_record"] = record

        with open(yaml_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

        return True
    except Exception as e:
        print(f"Error al actualizar YAML {yaml_path}: {e}")
        return False

def move_fix_file(yaml_path, new_status="implemented"):
    if "pending" in yaml_path.parts:
        parts = list(yaml_path.parts)
        idx = len(parts) - 1 - parts[::-1].index("pending")
        parts[idx] = new_status
        new_path = Path(*parts)
        new_path.parent.mkdir(parents=True, exist_ok=True)
        yaml_path.rename(new_path)
        print(f"Archivo de fix movido a: {new_status}/")
        return new_path
    return yaml_path

def update_index_implemented(index_path, hash_code, new_path_rel, new_status="implemented", summary_info=None):
    if not index_path.exists():
        return False

    try:
        with open(index_path, "r", encoding="utf-8") as f:
            index_data = yaml.safe_load(f) or {}

        fixes_list = index_data.get("fixes", [])
        updated = False
        for fix in fixes_list:
            if fix.get("hash") == hash_code or fix.get("fix_id") == hash_code or Path(fix.get("path")).name == Path(new_path_rel).name:
                fix["status"] = new_status
                fix["path"] = str(new_path_rel)
                if summary_info:
                    fix["resolved"] = summary_info.get("resolved", "")
                updated = True
                break

        if not updated and summary_info:
            fixes_list.append({
                "hash": hash_code,
                "fix_id": summary_info.get("fix_id"),
                "project_key": summary_info.get("project_key", "shared"),
                "status": new_status,
                "title": summary_info.get("title", ""),
                "path": str(new_path_rel),
                "related_fixes": [],
                "legacy_references": [],
                "summary": summary_info.get("summary", ""),
                "resolved": summary_info.get("resolved", "")
            })

        index_data["fixes"] = fixes_list
        index_data["last_updated"] = datetime.now().isoformat(timespec='seconds')

        with open(index_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(index_data, f, allow_unicode=True, sort_keys=False)

        return True
    except Exception as e:
        print(f"Error al actualizar 00-index.yaml: {e}")
        return False

def print_native_briefing(fix_key, fix_data):
    fix_id = fix_data.get("fix_id")
    title = fix_data.get("title", "Fix sin título")
    
    problem = fix_data.get("problem") or {}
    problem_desc = problem.get("description") if isinstance(problem, dict) else problem

    resolved_q = fix_data.get("resolved_question") or {}
    resolved_ans = resolved_q.get("answer") if isinstance(resolved_q, dict) else ""

    scope = fix_data.get("scope") or {}
    can_modify = scope.get("affected_paths") or []
    cannot_modify = scope.get("out_of_scope") or []

    impl = fix_data.get("implementation") or {}
    steps = impl.get("steps") or []

    val = fix_data.get("validation") or {}
    commands = val.get("commands") or []

    print("\n=== INSTRUCCIONES PARA EL AGENTE (motor: native) ===")
    print("No se ha invocado ningún modelo externo. TÚ, el agente que está ejecutando esta")
    print("sesión, debes implementar el fix usando tus propias herramientas de edición y shell.\n")
    print(f"Fix: {fix_id} — {title}")
    print(f"Propósito: {problem_desc}\n")
    print(f"¿Qué resolvimos en este fix?: {resolved_ans}\n")

    print("--- PASOS MECÁNICOS A IMPLEMENTAR ---")
    for step in steps:
        print(f"- {step}")

    print("\n--- PLAN DE VERIFICACIÓN ---")
    for cmd in commands:
        print(f"- {cmd}")

    print("\n--- REGLAS DE SEGURIDAD ---")
    print("SOLO puedes modificar estos archivos:")
    for f in can_modify:
        print(f"  - {f}")
    if cannot_modify:
        print("NUNCA modifiques estos archivos:")
        for f in cannot_modify:
            print(f"  - {f}")

    print(f"\nCuando termines de implementar y verificar el fix, marca su estado ejecutando:")
    print(f"  ./tools/fixes-agent/apply-fix {fix_key} --mark-resolved")
    print("(o --mark-failed si no se pudo completar el fix).\n")

async def run_gemini_engine(fix_data, can_modify, cannot_modify, allow_commands):
    try:
        from google.antigravity import Agent, LocalAgentConfig
        from google.antigravity.hooks import policy
    except ImportError:
        print("Error: No se pudo importar 'google.antigravity'.")
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Error: --engine gemini requiere la variable de entorno GEMINI_API_KEY.")
        sys.exit(1)

    workspace_root = Path.cwd()
    can_modify_abs = [os.path.abspath(os.path.join(workspace_root, p)) for p in can_modify]
    cannot_modify_abs = [os.path.abspath(os.path.join(workspace_root, p)) for p in cannot_modify]

    def check_write_allowed(tool_args):
        keys = ["TargetFile", "AbsolutePath", "TargetPath", "file_path", "path", "Target"]
        path_val = None
        for k in keys:
            if k in tool_args:
                path_val = tool_args[k]
                break
        if not path_val:
            return True

        abs_path = os.path.abspath(path_val)
        for block in cannot_modify_abs:
            if abs_path == block or abs_path.startswith(block + os.sep):
                return True
        for allow in can_modify_abs:
            if abs_path == allow or abs_path.startswith(allow + os.sep):
                return False
        return True

    write_tools = ["create_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content"]
    policies = []
    for tool_name in write_tools:
        policies.append(policy.deny(tool_name, when=check_write_allowed, name=f"restrict_{tool_name}"))

    if allow_commands:
        policies.append(policy.allow("run_command"))
    else:
        policies.append(policy.confirm_run_command())

    steps = "\n".join([f"- {step}" for step in fix_data.get("implementation", {}).get("steps", [])])
    commands = "\n".join([f"- {cmd}" for cmd in fix_data.get("validation", {}).get("commands", [])])

    instructions = f"""
    Eres un asistente de programación experto configurado con un alcance muy específico.
    Tu objetivo es implementar el fix técnico descrito en las siguientes instrucciones.

    --- INSTRUCCIONES DE IMPLEMENTACIÓN ---
    {steps}

    --- PLAN DE VERIFICACIÓN ---
    {commands}

    REGLAS DE SEGURIDAD CRÍTICAS:
    1. Solo tienes permitido modificar los archivos listados en `can_modify`.
    2. Cualquier intento de modificar otros archivos será bloqueado por políticas de seguridad del SDK.
    """

    config = LocalAgentConfig(
        system_instructions=instructions,
        policies=policies,
        api_key=api_key
    )

    print("\nIniciando agente de ejecución de fixes (Gemini/Antigravity)...")
    async with Agent(config) as agent:
        prompt = "Comienza a implementar el fix."
        response = await agent.chat(prompt)
        async for chunk in response:
            print(chunk, end="", flush=True)
        print()

    success = input("¿El fix se ejecutó y validó exitosamente? [y/N]: ").strip().lower()
    return success in ["y", "yes", "s", "si"]

def main():
    parser = argparse.ArgumentParser(
        description="Ejecuta/aplica un fix específico leyendo su archivo de prompt (YAML o Markdown legado)."
    )
    parser.add_argument("fix_key", type=str, help="Clave del fix o hash corto a aplicar")
    parser.add_argument("--engine", choices=["native", "gemini"], default="native",
                         help="'native' (default): imprime el brief. 'gemini': delega la implementación a un agente de Gemini.")
    parser.add_argument("--allow-commands", action="store_true", help="Solo aplica con --engine gemini.")
    parser.add_argument("--mark-resolved", action="store_true",
                         help="Marca el fix como implemented en YAML y lo mueve en el disco e índice.")
    parser.add_argument("--mark-failed", action="store_true",
                         help="Marca el fix como failed.")
    args = parser.parse_args()

    config = load_config()
    fixes_dir = config.get("fixes_dir", "prompts/ai/fixes")

    print(f"Buscando el archivo de fix para la clave '{args.fix_key}'...")
    yaml_path = find_fix_file(fixes_dir, args.fix_key)
    if not yaml_path or not yaml_path.exists():
        print(f"Error: No se pudo encontrar ningún archivo de fix que coincida con '{args.fix_key}'.")
        sys.exit(1)

    print(f"Archivo de fix encontrado: {yaml_path}")

    try:
        fix_data = load_fix_data(yaml_path)
    except Exception as e:
        print(f"Error al parsear el archivo de fix: {e}")
        sys.exit(1)

    fix_id = fix_data.get("fix_id", yaml_path.stem)
    hash_val = fix_data.get("hash", fix_id.split("-")[-2] if "-" in fix_id else fix_id)
    title = fix_data.get("title", "Fix sin título")
    status = fix_data.get("status", "pending")
    
    project = fix_data.get("project", {})
    project_key = project.get("key", "shared") if isinstance(project, dict) else project
    
    scope = fix_data.get("scope") or {}
    can_modify = scope.get("affected_paths") or []
    cannot_modify = scope.get("out_of_scope") or []

    index_path = Path(fixes_dir) / "00-index.yaml"

    if args.mark_resolved or args.mark_failed:
        new_status = "implemented" if args.mark_resolved else "failed"
        
        # Obtener los archivos modificados a partir de git status o entrada
        modified = []
        try:
            res = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
            for line in res.stdout.splitlines():
                if line.startswith(" M ") or line.startswith("M "):
                    modified.append(line.split()[-1])
        except Exception:
            pass

        update_yaml_status_and_record(yaml_path, new_status, modified_files=modified)
        
        # Mover archivo de pending a implemented/failed
        new_path = yaml_path
        if args.mark_resolved:
            new_path = move_fix_file(yaml_path, "implemented")
        
        # Actualizar índice
        new_path_rel = new_path.resolve().relative_to(Path.cwd().resolve())
        summary_info = {
            "fix_id": fix_id,
            "project_key": project_key,
            "title": title,
            "summary": fix_data.get("problem", {}).get("description", "")[:100] if isinstance(fix_data.get("problem"), dict) else "",
            "resolved": fix_data.get("resolved_question", {}).get("answer", "") if isinstance(fix_data.get("resolved_question"), dict) else ""
        }
        update_index_implemented(index_path, hash_val, new_path_rel, new_status, summary_info)
        
        print(f"\nFix '{fix_id}' marcado como '{new_status}' exitosamente.")
        return

    if status not in ["pending", "approved"]:
        print(f"Advertencia: El estado del fix es '{status}'. Normalmente solo se aplican fixes en estado 'pending' o 'approved'.")

    if args.engine == "gemini":
        success = asyncio.run(run_gemini_engine(fix_data, can_modify, cannot_modify, args.allow_commands))
        if success:
            update_yaml_status_and_record(yaml_path, "implemented")
            new_path = move_fix_file(yaml_path, "implemented")
            new_path_rel = new_path.resolve().relative_to(Path.cwd().resolve())
            summary_info = {
                "fix_id": fix_id,
                "project_key": project_key,
                "title": title,
                "summary": fix_data.get("problem", {}).get("description", "")[:100] if isinstance(fix_data.get("problem"), dict) else "",
                "resolved": fix_data.get("resolved_question", {}).get("answer", "") if isinstance(fix_data.get("resolved_question"), dict) else ""
            }
            update_index_implemented(index_path, hash_val, new_path_rel, "implemented", summary_info)
            print("\n¡Fix implementado y marcado como implemented!")
        else:
            print("\nEl fix no fue marcado como exitoso.")
    else:
        print_native_briefing(args.fix_key, fix_data)

if __name__ == "__main__":
    main()
